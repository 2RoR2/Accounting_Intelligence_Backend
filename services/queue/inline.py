"""In-process extraction runner. PostgreSQL is the queue; there is no Redis.

A delivery reserved by attempts.reserve_dispatch() is handed to a bounded thread
pool in this process. The worker thread claims it through the same SQL fence the
RQ worker uses (attempts.claim_delivery), so a duplicate or stale hand-off cannot
run or persist anything.

A supervisor thread, started from the API lifespan, repeats what the separate
queue-supervisor service did: close expired leases and dispatch waiting jobs.
It polls every QUEUE_SUPERVISOR_INTERVAL_SECONDS only while there is work: an open
job in pending_jobs or a document running here. With none it stops querying, so an
idle API leaves the database alone and Neon can scale it to zero. It wakes when a job
starts in this process, after a signed-in user's API request (the database is awake for
that request anyway), or after QUEUE_SUPERVISOR_IDLE_SECONDS as a safety net.

Extraction here is OCR on a few CPU threads plus one outbound model request, so a
small pool is enough. INLINE_WORKERS (default 2, 1-8) bounds concurrent documents
and therefore peak memory.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)

_lock = threading.Lock()
_inflight: set[str] = set()
_executor: ThreadPoolExecutor | None = None
_supervisor: threading.Thread | None = None
_stop = threading.Event()
# Set to make the supervisor run a cycle now instead of finishing its wait.
_wake = threading.Event()
# monotonic time the last cycle ended, and whether the supervisor is waiting with no work.
_last_cycle = 0.0
_idle = False


class InlineQueueFull(RuntimeError):
    """Every worker thread is busy. Raised before the token is taken, so nothing can run it;
    attempts.publish() puts the reservation back in pending for a later dispatch."""


def max_workers() -> int:
    text = os.getenv('INLINE_WORKERS', '2').strip()
    if not text.isdecimal() or not 1 <= int(text) <= 8:
        raise RuntimeError('INLINE_WORKERS must be an integer from 1 to 8')
    return int(text)


def capacity() -> int:
    """Free worker threads right now; dispatch reserves no more than this."""
    with _lock:
        return max(0, max_workers() - len(_inflight))


def inflight() -> int:
    with _lock:
        return len(_inflight)


def _pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=max_workers(), thread_name_prefix='extraction')
    return _executor


def submit(delivery) -> None:
    """Hand one reserved delivery to a worker thread. Raises when no thread is free."""
    with _lock:
        if delivery.dispatch_token in _inflight:
            return  # Already handed over; the SQL claim would reject a second run anyway.
        if len(_inflight) >= max_workers():
            raise InlineQueueFull('INLINE_QUEUE_FULL')
        _inflight.add(delivery.dispatch_token)
        pool = _pool()
    try:
        pool.submit(_run, delivery)
    except BaseException:
        with _lock:
            _inflight.discard(delivery.dispatch_token)
        raise
    # A running document needs its lease watched: bring an idle supervisor back to polling.
    _wake.set()


def _run(delivery) -> None:
    from services.queue.jobs import process_inline_delivery
    try:
        process_inline_delivery(delivery)
    except Exception:
        # The failure is already recorded against the claim; never kill the pool thread.
        log.exception('Inline extraction failed for document %s', delivery.document_id)
    finally:
        with _lock:
            _inflight.discard(delivery.dispatch_token)
        _wake_dispatch()


def _wake_dispatch() -> None:
    """A thread just became free: pull the next waiting job without waiting for the timer."""
    if _stop.is_set():
        return
    try:
        from services.queue.durable import dispatch_due_jobs
        dispatch_due_jobs()
    except Exception:
        log.exception('Inline dispatch after completion failed; the supervisor will retry')


def stale_lease_seconds() -> int:
    """A live worker heartbeats every 30 s; three missed beats mean nobody is running the job."""
    text = os.getenv('INLINE_STALE_LEASE_SECONDS', '90').strip()
    if not text.isdecimal() or not 60 <= int(text) <= 3600:
        raise RuntimeError('INLINE_STALE_LEASE_SECONDS must be an integer from 60 to 3600')
    return int(text)


def release_orphaned_leases() -> int:
    """Expire leases whose worker stopped heartbeating, so recovery can retry them now.

    An inline job lives in the process that claimed it. After a restart (deploy, crash,
    or a free host waking from sleep) nothing runs it, yet its lease would block the
    document for up to the 30-minute processing window. Expiring it lets the ordinary
    recovery path close the attempt, keep its history and schedule a bounded retry.

    Only leases that have not been renewed for INLINE_STALE_LEASE_SECONDS are touched, so
    a job running in another live process (a second worker, or a teammate's API on a
    shared database) is never cut short, and the same queue scope as dispatch applies.
    """
    from database.connection import connect
    from services.queue.scope import scope_bindings, scope_clause
    with connect() as db:
        rows = db.execute("""UPDATE pending_jobs j
            SET dispatch_expires_at = CASE WHEN j.status='dispatched'
                    THEN clock_timestamp() - interval '1 second' ELSE j.dispatch_expires_at END,
                processing_expires_at = CASE WHEN j.status='processing'
                    THEN clock_timestamp() - interval '1 second' ELSE j.processing_expires_at END,
                updated_at = clock_timestamp()
            FROM documents d
            WHERE d.id=j.document_id AND j.status IN ('dispatched','processing')
              AND GREATEST(j.heartbeat_at, j.updated_at) < clock_timestamp() - (%s * interval '1 second')
            """ + scope_clause() + " RETURNING j.id",
            (stale_lease_seconds(), *scope_bindings())).fetchall()
    return len(rows)


def idle_seconds() -> int:
    """Longest wait with no work before one safety-net cycle; 0 waits only for a wake-up.

    A wake-up covers every job this process creates. The safety net covers a job another
    process left behind (a stopped `manage.py reread-documents`, a teammate's API on the
    same database) while nobody uses the app. Each one costs Neon about 5 minutes awake.
    """
    text = os.getenv('QUEUE_SUPERVISOR_IDLE_SECONDS', '21600').strip()
    if not text.isdecimal() or not (int(text) == 0 or 60 <= int(text) <= 86400):
        raise RuntimeError('QUEUE_SUPERVISOR_IDLE_SECONDS must be 0 or an integer from 60 to 86400')
    return int(text)


def has_open_jobs() -> bool:
    """Whether any job in the queue scope still needs dispatch or lease recovery.

    pending (due now or later), dispatched and processing jobs all do; succeeded, failed
    and cancelled jobs never change again. With none, a cycle can find nothing to do
    until a new job is scheduled.
    """
    from database.connection import connect
    from services.queue.scope import scope_bindings, scope_clause
    with connect() as db:
        row = db.execute("""SELECT EXISTS (SELECT 1 FROM pending_jobs j
            JOIN documents d ON d.id=j.document_id AND d.tenant_id=j.tenant_id
            WHERE j.status IN ('pending','dispatched','processing')""" + scope_clause() + ") AS open",
            scope_bindings()).fetchone()
    return bool(row['open'])


def run_cycle() -> tuple[int, int]:
    from services.agents.dispatcher import tick as agent_tick
    from services.queue.durable import dispatch_due_jobs, recover_expired_jobs
    if os.getenv('INLINE_RECOVER_ON_START', 'true').strip().lower() == 'true':
        released = release_orphaned_leases()
        if released:
            log.info('Released %s lease(s) whose worker stopped heartbeating', released)
    recovered = recover_expired_jobs()
    dispatched = dispatch_due_jobs(limit=int(os.getenv('QUEUE_DISPATCH_BATCH', '50')))
    # Agent jobs (AG-08): no-op with AGENTS off or a document running; never raises, never keeps the cycle busy.
    agent_tick()
    return recovered, dispatched


def _supervise(interval: float, idle: int) -> None:
    # Each cycle first releases leases nobody is heartbeating (see release_orphaned_leases),
    # so a job left by a restarted process is retried within about INLINE_STALE_LEASE_SECONDS.
    global _last_cycle, _idle
    while not _stop.is_set():
        busy = True
        try:
            recovered, dispatched = run_cycle()
            if recovered or dispatched:
                log.info('queue cycle: recovered=%s dispatched=%s', recovered, dispatched)
            busy = bool(recovered or dispatched or inflight() or has_open_jobs())
        except Exception:
            # Keep polling: the database may be waking up, and a job may be waiting.
            log.exception('Inline queue cycle failed')
        if not busy and not _idle:
            log.info('Queue idle: no open jobs; the supervisor stops polling until there is work')
        _idle, _last_cycle = not busy, time.monotonic()
        _wake.wait(interval if busy else (idle or None))
        _wake.clear()


def nudge() -> None:
    """A signed-in user's API request just used the database (main._nudge_queue_after): let an idle
    supervisor run one cycle while the database is awake.

    Catches jobs this process did not start itself. At most one cycle per minute, and none
    while the supervisor is already polling.
    """
    if not _idle or _supervisor is None:
        return
    gap = max(60.0, float(os.getenv('QUEUE_SUPERVISOR_INTERVAL_SECONDS', '5') or 5))
    if time.monotonic() - _last_cycle >= gap:
        _wake.set()


def start_supervisor() -> bool:
    """Start the background recovery/dispatch loop once per process."""
    global _supervisor
    if os.getenv('INLINE_SUPERVISOR', 'true').strip().lower() != 'true':
        return False
    with _lock:
        if _supervisor is not None and _supervisor.is_alive():
            return False
        _stop.clear()
        interval = max(1.0, float(os.getenv('QUEUE_SUPERVISOR_INTERVAL_SECONDS', '5')))
        _supervisor = threading.Thread(target=_supervise, args=(interval, idle_seconds()),
                                       name='queue-supervisor', daemon=True)
        _supervisor.start()
    return True


def stop_supervisor(timeout: float = 5.0) -> None:
    """Stop dispatching. Running documents finish or are recovered by their lease."""
    global _supervisor, _executor, _idle
    _stop.set()
    _wake.set()
    thread, _supervisor = _supervisor, None
    if thread is not None:
        thread.join(timeout=timeout)
    pool, _executor = _executor, None
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)
    _idle = False
    _wake.clear()


def status() -> dict:
    return {'backend': 'inline', 'workers': max_workers(), 'busy': inflight(),
            'supervisor': bool(_supervisor is not None and _supervisor.is_alive()), 'idle': _idle}
