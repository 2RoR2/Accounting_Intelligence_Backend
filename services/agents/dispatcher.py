"""The agent job queue and scheduler tick (plan 5.7, 6.4; docs/specs/AG-08.md).

No model runs here. The queue supervisor's cycle (services/queue/inline.run_cycle) calls ``tick()`` once per cycle.
With ``AGENTS`` off, the default, the tick returns at once. With it on, the tick:

1. does nothing while this process is extracting a document (extraction comes first: the small profile has 512 MB);
2. releases ``agent_jobs`` rows whose worker died (a claim older than ``AGENT_JOB_LEASE_SECONDS``);
3. queues one row per company and period for each scheduled job in ``services/agents/jobs/``;
4. wakes one agent worker thread, which claims due rows one at a time (``FOR UPDATE SKIP LOCKED``, so a row is
   claimed once across threads and processes), runs the handler, and records success, a retry with backoff, or
   failure once the row's ``max_attempts`` are used.

The tick never changes whether the supervisor keeps polling, so an idle API still leaves the database alone
(OPS-01). Handlers live in ``services/agents/playbooks/`` and ``services/agents/jobs/`` and are found by folder:
a later package adds a file, never an entry here.
"""
from __future__ import annotations

import importlib
import logging
import os
import pkgutil
import re
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import ModuleType

from services.agents.config import AGENTS

log = logging.getLogger(__name__)

# (package, scheduled): playbooks run on events, jobs on the clock.
PACKAGES = (("services.agents.playbooks", False), ("services.agents.jobs", True))
MIN_EVERY = timedelta(hours=1)
RETRY_BASE_SECONDS = 60
RETRY_MAX_SECONDS = 3600
ERROR_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,99}$")
JOB_TYPE = re.compile(r"^[a-z][a-z0-9_.:-]{0,99}$")


class DiscoveryError(RuntimeError):
    """A file in a handler folder does not follow the contract; the tick runs nothing until it is fixed."""


@dataclass(frozen=True)
class Handler:
    job_type: str
    agent: str
    run: Callable[[dict], object]
    every: timedelta | None
    module: str
    ready: Callable[[], bool] | None = None  # a module's READY(): False means there is nothing to queue


# ------------------------------------------------------------------------------------------------ settings

def enabled() -> bool:
    return os.getenv("AGENTS", "off").strip().lower() in {"on", "true", "1"}


def lease_seconds() -> int:
    """How long a claim may last before the tick treats its worker as dead."""
    text = os.getenv("AGENT_JOB_LEASE_SECONDS", "1800").strip()
    if not text.isdecimal() or not 60 <= int(text) <= 86400:
        raise RuntimeError("AGENT_JOB_LEASE_SECONDS must be an integer from 60 to 86400")
    return int(text)


def _scope() -> str | None:
    """The same company boundary as extraction (QUEUE_TENANT_ID), for a local API on a shared database."""
    from services.queue.scope import queue_tenant_id
    return queue_tenant_id()


# ------------------------------------------------------------------------------------------------ discovery

def _modules(package: str) -> Iterable[ModuleType]:
    root = importlib.import_module(package)
    for info in sorted(pkgutil.iter_modules(root.__path__), key=lambda item: item.name):
        if not info.name.startswith("_"):
            yield importlib.import_module(f"{package}.{info.name}")


def discover(packages: Iterable[tuple[str, bool]] = PACKAGES) -> dict[str, Handler]:
    """Every handler in the folders, by job type. Raises DiscoveryError for a file that breaks the contract."""
    found: dict[str, Handler] = {}
    for package, scheduled in packages:
        for module in _modules(package):
            name = module.__name__
            job_type, agent, run = (getattr(module, key, None) for key in ("JOB_TYPE", "AGENT", "run"))
            every = getattr(module, "EVERY", None)
            if not isinstance(job_type, str) or not JOB_TYPE.match(job_type):
                raise DiscoveryError(f"{name}: JOB_TYPE must be a lower-case name of at most 100 characters")
            if agent not in AGENTS:
                raise DiscoveryError(f"{name}: AGENT must be one of {', '.join(AGENTS)}")
            if not callable(run):
                raise DiscoveryError(f"{name}: run(job) is missing")
            if scheduled and (not isinstance(every, timedelta) or every < MIN_EVERY):
                raise DiscoveryError(f"{name}: a scheduled job needs EVERY, a timedelta of at least 1 hour")
            if not scheduled and every is not None:
                raise DiscoveryError(f"{name}: a playbook runs on events and has no EVERY")
            if job_type in found:
                raise DiscoveryError(f"{name}: JOB_TYPE {job_type} is already used by {found[job_type].module}")
            found[job_type] = Handler(job_type, str(agent), run, every if scheduled else None, name,
                                      getattr(module, "READY", None))
    return found


# ------------------------------------------------------------------------------------------------ queue steps

def release_expired(db, lease: int | None = None) -> int:
    """A running row whose claim is older than the lease: back to queued (due now), or failed when it has no
    attempts left. The claim token is cleared, so the dead worker can never record a result."""
    scope = _scope()
    rows = db.execute("""UPDATE agent_jobs
        SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
            finished_at = CASE WHEN attempts >= max_attempts THEN clock_timestamp() END,
            run_after = clock_timestamp(), claim_token = NULL, claimed_at = NULL,
            last_error_code = 'AGENT_JOB_LEASE_EXPIRED'
        WHERE status = 'running' AND claimed_at < clock_timestamp() - (%s * interval '1 second')
          AND (%s::uuid IS NULL OR tenant_id = %s::uuid)
        RETURNING id""", (lease or lease_seconds(), scope, scope)).fetchall()
    return len(rows)


def period_start(every: timedelta, now: datetime) -> datetime:
    """The start of the period `now` falls in: a whole multiple of `every` since 1970-01-01 UTC."""
    step = int(every.total_seconds())
    return datetime.fromtimestamp(int(now.timestamp()) // step * step, UTC)


def schedule_due(db, handlers: dict[str, Handler], now: datetime | None = None) -> int:
    """Queue each scheduled job once per company and period, for companies with an active agent user of its agent.
    A period that already has a row, in any status, is never queued again. No scheduled job, no query."""
    now = now or datetime.now(UTC)
    scope = _scope()
    queued = 0
    for handler in handlers.values():
        if handler.every is None or (handler.ready is not None and not handler.ready()):
            continue
        start = period_start(handler.every, now)
        key = f"{handler.job_type}@{start.isoformat()}"
        rows = db.execute("""INSERT INTO agent_jobs(tenant_id, agent_key, job_type, run_after, dedupe_key)
            SELECT u.tenant_id, %(agent)s, %(type)s, %(start)s, %(key)s
            FROM users u JOIN tenants t ON t.id = u.tenant_id AND t.status = 'active'
            WHERE u.role = 'agent' AND u.agent_key = %(agent)s AND u.status = 'active'
              AND (%(scope)s::uuid IS NULL OR u.tenant_id = %(scope)s::uuid)
              AND NOT EXISTS (SELECT 1 FROM agent_jobs j WHERE j.tenant_id = u.tenant_id AND j.dedupe_key = %(key)s)
            ON CONFLICT DO NOTHING
            RETURNING id""", {"agent": handler.agent, "type": handler.job_type, "start": start, "key": key,
                              "scope": scope}).fetchall()
        queued += len(rows)
    return queued


# Job types still claimed while their company is stopped, its agent paused or a platform hold is in force (AG-38).
# Report-only: such a job takes no agent action, makes no proposal, calls no model and never reaches the runner. The
# SEC-05 security digest is here because it is what tells the admins that the stop switch is on. Only claiming is
# exempt; the runner's stop check is unchanged. Adding a type needs a spec decision and a test
# (tests/integration/test_agent_stops_postgres.py).
RUNS_WHILE_STOPPED = frozenset({"security.digest"})


def claim(db, job_types: Iterable[str]) -> dict | None:
    """Claim the next due row of a known type, or None. A row is claimed by one worker only.

    A company that is stopped has no job claimed (AG-38): its stop switch (``agent_lane_state`` row ``*``), the job's
    agent paused (``agent.<agent_key>``), or a platform hold in force over it or over every company (RBAC-03). Its
    rows stay queued and run once the stop is lifted. A lane's pause is checked when the agent decides, since one job
    may touch several lanes. The report-only types in ``RUNS_WHILE_STOPPED`` are claimed regardless. The holds are
    read for every claim, so if they cannot be read nothing is claimed.

    A stop may be committed while the claiming statement runs. So the stops are read again under the hold and stop
    locks, which the caller's transaction then keeps until its claim is committed; a job of a company stopped
    meanwhile goes back as it was, and the next due one is tried (its statement sees that stop)."""
    types = sorted(job_types)
    if not types:
        return None
    put_back = set()
    while (job := _claim_next(db, types)) is not None:
        if job["job_type"] in RUNS_WHILE_STOPPED or not _stopped(db, job):
            return job
        db.execute("""UPDATE agent_jobs SET status = 'queued', attempts = attempts - 1, claim_token = NULL,
                claimed_at = NULL WHERE id = %s AND claim_token = %s""", (job["id"], job["claim_token"]))
        log.info("Agent job %s (%s) put back: the company was stopped while it was claimed", job["id"],
                 job["job_type"])
        if job["id"] in put_back:  # the claiming statement does not see this stop: leave the round, never spin
            return None
        put_back.add(job["id"])
    return None


def _stopped(db, job: dict) -> bool:
    from services.agents import policy_store
    policy_store.share_stops(db, job["tenant_id"])
    stops = policy_store.stops(db, job["tenant_id"])
    return stops["company"] or job["agent_key"] in stops["agents"]


def _claim_next(db, types: list[str]) -> dict | None:
    scope = _scope()
    row = db.execute("""WITH due AS (
            SELECT id FROM agent_jobs j
            WHERE j.status = 'queued' AND j.run_after <= clock_timestamp() AND j.job_type = ANY(%s)
              AND (%s::uuid IS NULL OR j.tenant_id = %s::uuid)
              AND (j.job_type = ANY(%s)
                   OR (NOT EXISTS (SELECT 1 FROM agent_lane_state s WHERE s.tenant_id = j.tenant_id AND s.paused
                                   AND (s.lane = '*' OR s.lane = 'agent.' || j.agent_key))
                       AND NOT EXISTS (SELECT 1 FROM platform_holds h
                                       WHERE h.event = 'placed' AND (h.tenant_id = j.tenant_id OR h.tenant_id IS NULL)
                                         AND NOT EXISTS (SELECT 1 FROM platform_holds l
                                                         WHERE l.event = 'lifted' AND l.hold_id = h.id))))
            ORDER BY j.run_after, j.created_at, j.id
            LIMIT 1 FOR UPDATE OF j SKIP LOCKED)
        UPDATE agent_jobs j
        SET status = 'running', attempts = j.attempts + 1, claim_token = gen_random_uuid(),
            claimed_at = clock_timestamp(), finished_at = NULL
        FROM due WHERE j.id = due.id
        RETURNING j.*""", (types, scope, scope, sorted(RUNS_WHILE_STOPPED))).fetchone()
    return dict(row) if row else None


def error_code(error: BaseException) -> str:
    code = getattr(error, "code", None)
    return code if isinstance(code, str) and ERROR_CODE.match(code) else "AGENT_JOB_FAILED"


def finish(db, job: dict, error: BaseException | None = None) -> str | None:
    """Record the result of a claimed run: succeeded; queued again with backoff while attempts remain; or failed.
    Returns the new status, or None when this claim is no longer current (released after a crash)."""
    if error is None:
        row = db.execute("""UPDATE agent_jobs SET status = 'succeeded', finished_at = clock_timestamp(),
                last_error_code = NULL
            WHERE id = %s AND claim_token = %s AND status = 'running' RETURNING status""",
                         (job["id"], job["claim_token"])).fetchone()
    else:
        row = db.execute("""UPDATE agent_jobs
            SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                finished_at = CASE WHEN attempts >= max_attempts THEN clock_timestamp() END,
                run_after = clock_timestamp()
                    + LEAST(%s, %s * power(2, GREATEST(attempts - 1, 0))) * interval '1 second',
                claim_token = NULL, claimed_at = NULL, last_error_code = %s
            WHERE id = %s AND claim_token = %s AND status = 'running' RETURNING status""",
                         (RETRY_MAX_SECONDS, RETRY_BASE_SECONDS, error_code(error), job["id"],
                          job["claim_token"])).fetchone()
    return row["status"] if row else None


# ------------------------------------------------------------------------------------------------ running

def documents_running() -> bool:
    """Whether this process is extracting a document. An agent job never starts then (small profile)."""
    from services.queue import inline
    return inline.inflight() > 0


def _connect():
    from database.connection import connect
    return connect()


def run_one(handlers: dict[str, Handler], connect=_connect) -> dict | None:
    """Claim one due job and run it outside the claim's transaction. Returns the row with its final `outcome`, or
    None when nothing was due."""
    with connect() as db:
        job = claim(db, handlers)
    if job is None:
        return None
    error = None
    try:
        handlers[job["job_type"]].run(job)
    except Exception as caught:  # noqa: BLE001  a handler failure is the job's, never the worker's
        error = caught
        log.warning("Agent job %s (%s) failed: %s", job["id"], job["job_type"], error_code(caught))
    with connect() as db:
        job["outcome"] = finish(db, job, error)
    return job


def drain(handlers: dict[str, Handler], connect=_connect, limit: int = 100) -> int:
    """Run due jobs one at a time until none is due, a document starts, or `limit` jobs have run."""
    done = 0
    while done < limit and not _stop.is_set() and not documents_running():
        if run_one(handlers, connect) is None:
            break
        done += 1
    return done


# ------------------------------------------------------------------------------------------------ the tick

_lock = threading.Lock()
_wake = threading.Event()
_stop = threading.Event()
_worker: threading.Thread | None = None
_closed = False  # the API is shutting down: no worker starts until ``start()``
_handlers: dict[str, Handler] | None = None


def handlers() -> dict[str, Handler]:
    global _handlers
    if _handlers is None:
        _handlers = discover()
    return _handlers


def _work() -> None:
    while not _stop.is_set():
        _wake.wait()
        _wake.clear()
        if _stop.is_set():
            return
        try:
            drain(handlers())
        except Exception:
            log.exception("Agent worker failed; the next tick tries again")


def _ensure_worker() -> None:
    global _worker
    with _lock:
        if _closed:
            return
        if _worker is None or not _worker.is_alive():
            _stop.clear()
            _worker = threading.Thread(target=_work, name="agent-worker", daemon=True)
            _worker.start()
    _wake.set()


def tick() -> dict | None:
    """One scheduler tick, called from the supervisor cycle. Never raises; returns what it did, or None when off or
    when a document is running."""
    if not enabled() or documents_running():
        return None
    try:
        found = handlers()
        if not found:
            return {"released": 0, "scheduled": 0}
        with _connect() as db:
            released = release_expired(db)
            scheduled = schedule_due(db, found)
        _ensure_worker()
        return {"released": released, "scheduled": scheduled}
    except Exception:
        log.exception("Agent tick failed; extraction is not affected")
        return None


def start() -> None:
    """The API starts (``main.lifespan``): a tick may start the worker again after ``stop(final=True)``."""
    global _closed
    with _lock:
        _closed = False


def stop(timeout: float = 5.0, *, final: bool = False) -> None:
    """Stop the agent worker (tests, and the API's shutdown: ``main.lifespan``, AG-38). The worker finishes the job it
    is running and claims no other; one still running after ``timeout`` is released by its lease. Once the thread has
    ended the stop is cleared, so a later start (a new lifespan, a test's own ``drain``) works again.

    ``final`` is the API's shutdown: a supervisor tick that is still running when the wait for it ends would start a
    new worker, so none starts until ``start()``."""
    global _worker, _closed
    with _lock:
        _closed = _closed or final
        _stop.set()
        _wake.set()
        thread, _worker = _worker, None
    if thread is not None:
        thread.join(timeout=timeout)
    if thread is None or not thread.is_alive():
        _stop.clear()
        _wake.clear()
