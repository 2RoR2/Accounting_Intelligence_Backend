"""Concurrent-upload load test (SC5) and first-pass exception rate (SC4) against a running backend.

usage:
  python scripts/load_test.py --base-url http://127.0.0.1:8791 --email accountant@fnb.demo.test \
      --password-env LOADTEST_PASSWORD --pack ai/synthetic/output/packs/fnb \
      [--smtp-sink 127.0.0.1:465] [--server-pid PID] [--timeout-minutes 30] [--out runs/load-test.json]

What it does, in order:
1. Signs in through the API like the web app (POST /api/auth/login, then /api/auth/verify-mfa). Accountants get a
   one-time code by email: with --smtp-sink the script runs a local TLS SMTP listener and reads the code from the
   message the backend sends to it (point the backend at it with EMAIL_PROVIDER=smtp, SMTP_HOST/PORT), so no email
   leaves the machine. Without it the code is read from stdin.
2. Picks the documents: from a company pack's documents.csv, every purchase supplier invoice, utility bill and
   receipt, then purchase debit notes, in file order, up to --count (default 50). Credit notes, sales documents
   and anything else are not used. The pack must not have been uploaded to this company before (a re-upload is a
   409 duplicate and is reported as such).
3. Starts every upload at once (asyncio + httpx, one request per document, kind=auto and accounts_payable as the
   Inbox sends them) and records each HTTP result.
4. Polls GET /api/documents until every accepted document has left uploaded/queued/processing/validating, or the
   timeout. Records drain time, per-document processing seconds (documents.processing_seconds via the API) and,
   with --server-pid, the backend's working-set memory (peak from the OS on Windows).
5. Reads the app's own first-pass result (GET /api/reports/workload: status just before the first human touch,
   exception or extracted) and the exception rows (GET /api/exceptions) for the uploaded documents.

Numbers are measured, never estimated. The password is read from an environment variable and never printed.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import email
import hashlib
import json
import math
import os
import re
import ssl
import statistics
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

WAITING = {"UPLOADED", "QUEUED", "PROCESSING", "VALIDATING"}
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
KINDS = ("supplier_invoice", "utility_bill", "receipt")


# ---------------------------------------------------------------- sign-in code sink
class SmtpSink:
    """Minimal implicit-TLS SMTP server on loopback that keeps the last sign-in code it receives."""

    def __init__(self, host, port):
        self.host, self.port = host, port
        self.codes: asyncio.Queue[str] = asyncio.Queue()
        self.server = None

    @staticmethod
    def _context():
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        from datetime import timedelta
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
                .not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
        folder = Path(tempfile.mkdtemp(prefix="smtp-sink-"))
        (folder / "c.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (folder / "k.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                         serialization.PrivateFormat.PKCS8,
                                                         serialization.NoEncryption()))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(folder / "c.pem", folder / "k.pem")
        return context

    async def start(self):
        self.server = await asyncio.start_server(self._session, self.host, self.port, ssl=self._context())

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()

    async def _session(self, reader, writer):
        async def say(line):
            writer.write((line + "\r\n").encode())
            await writer.drain()
        try:
            await say("220 loadtest-sink ESMTP")
            while True:
                raw = await reader.readline()
                if not raw:
                    break
                verb = raw.decode(errors="replace").strip().split(" ")[0].upper()
                if verb in ("EHLO", "HELO"):
                    await say("250-loadtest-sink")
                    await say("250 AUTH PLAIN LOGIN")
                elif verb == "AUTH":
                    await say("235 2.7.0 Accepted")
                elif verb in ("MAIL", "RCPT", "RSET", "NOOP"):
                    await say("250 OK")
                elif verb == "DATA":
                    await say("354 End data with <CR><LF>.<CR><LF>")
                    lines = []
                    while True:
                        line = await reader.readline()
                        if line in (b".\r\n", b".\n", b""):
                            break
                        lines.append(line[1:] if line.startswith(b"..") else line)
                    self._keep(b"".join(lines))
                    await say("250 OK queued")
                elif verb == "QUIT":
                    await say("221 Bye")
                    break
                else:
                    await say("250 OK")
        finally:
            writer.close()

    def _keep(self, data):
        message = email.message_from_bytes(data)
        for part in message.walk():
            if part.get_content_type() == "text/plain":
                text = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                found = re.search(r"sign-in code is (\d{6})", text)
                if found:
                    self.codes.put_nowait(found.group(1))


# ---------------------------------------------------------------- helpers
def pick_documents(pack: Path, count: int):
    with open(pack / "documents.csv", encoding="utf-8", newline="") as handle:
        rows = [r for r in csv.DictReader(handle) if r["direction"] == "purchase"]
    chosen = [r for r in rows if r["kind"] in KINDS] + [r for r in rows if r["kind"] == "debit_note"]
    if len(chosen) < count:
        raise SystemExit(f"The pack has only {len(chosen)} eligible purchase documents; {count} requested.")
    return chosen[:count]


def peak_memory_mb(pid):
    """(current, peak) working set in MB, or (None, None). Windows: the OS keeps the peak; elsewhere psutil RSS."""
    if not pid:
        return None, None
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        handle = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x0010, False, int(pid))
        if not handle:
            return None, None
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        try:
            if not ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return None, None
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
        return counters.WorkingSetSize / 2**20, counters.PeakWorkingSetSize / 2**20
    try:
        import psutil
        rss = psutil.Process(int(pid)).memory_info().rss / 2**20
        return rss, None
    except Exception:
        return None, None


def summary(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return {"n": 0}
    def pct(p):  # nearest-rank percentile (same as PostgreSQL percentile_disc)
        return values[max(0, min(len(values) - 1, math.ceil(p / 100 * len(values)) - 1))]
    return {"n": len(values), "mean": round(statistics.fmean(values), 2), "median": round(statistics.median(values), 2),
            "p90": round(pct(90), 2), "p95": round(pct(95), 2), "max": round(values[-1], 2), "min": round(values[0], 2)}


async def sign_in(client, email_address, password, sink):
    response = await client.post("/api/auth/login", json={"email": email_address, "password": password})
    response.raise_for_status()
    body = response.json()
    if not body.get("mfaRequired"):
        return body
    if body.get("mfaMethod") != "email":
        raise SystemExit("This script signs in accountants (emailed code); use an accountant account.")
    if sink:
        code = await asyncio.wait_for(sink.codes.get(), timeout=30)
    else:
        code = input("Sign-in code from the email: ").strip()
    response = await client.post("/api/auth/verify-mfa", json={"code": code})
    response.raise_for_status()
    return response.json()


async def upload_all(client, pack, documents, timeout):
    async def one(row):
        path = pack / row["file"]
        mime = "application/pdf" if path.suffix.lower() == ".pdf" else "image/jpeg"
        started = time.monotonic()
        try:
            response = await client.post("/api/documents", params={"kind": "auto", "category": "accounts_payable"},
                                         files={"file": (path.name, path.read_bytes(), mime)}, timeout=timeout)
            body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
            return {"document": row["document_id"], "kind": row["kind"], "file": row["file"],
                    "httpStatus": response.status_code, "id": body.get("id"), "seconds": round(time.monotonic() - started, 3),
                    "dispatchAccepted": body.get("dispatchAccepted"), "jobStatus": body.get("jobStatus"),
                    "error": None if response.status_code == 201 else str(body.get("detail") or response.text)[:300],
                    "startedAt": started}
        except Exception as error:  # a transport error is a result, not a crash
            return {"document": row["document_id"], "kind": row["kind"], "file": row["file"], "httpStatus": None,
                    "id": None, "seconds": round(time.monotonic() - started, 3), "error": f"{type(error).__name__}: {error}"[:300],
                    "startedAt": started}
    return await asyncio.gather(*(one(row) for row in documents))


async def run(args):
    pack = Path(args.pack)
    password = os.environ.get(args.password_env, "")
    if not password:
        raise SystemExit(f"Set the password in the {args.password_env} environment variable.")
    documents = pick_documents(pack, args.count)
    sink = None
    if args.smtp_sink:
        host, _, port = args.smtp_sink.rpartition(":")
        sink = SmtpSink(host, int(port))
        await sink.start()
    report = {"version": "load-test/1", "startedAt": datetime.now(timezone.utc).isoformat(), "baseUrl": args.base_url,
              "pack": pack.name, "count": len(documents), "documentKinds": dict(Counter(r["kind"] for r in documents)),
              "fileFormats": dict(Counter(Path(r["file"]).suffix.lower() for r in documents))}
    limits = httpx.Limits(max_connections=args.count + 10, max_keepalive_connections=args.count + 10)
    async with httpx.AsyncClient(base_url=args.base_url, headers=HEADERS, limits=limits, timeout=60) as client:
        await sign_in(client, args.email, password, sink)
        if sink:
            await sink.stop()
        idle_mb, _ = peak_memory_mb(args.server_pid)
        report["memoryIdleMb"] = round(idle_mb, 1) if idle_mb else None
        run_started = datetime.now(timezone.utc)
        t0 = time.monotonic()
        if args.observe:
            # Attach to an earlier run of the same pack: no uploads, the documents are found by file name.
            print(f"Signed in. Observing the {len(documents)} pack documents already in this company...", flush=True)
            uploads = [{"document": r["document_id"], "kind": r["kind"], "file": r["file"], "httpStatus": None,
                        "id": None, "error": "observe mode: not uploaded by this run"} for r in documents]
            report["uploads"] = {"observeMode": True}
        else:
            print(f"Signed in. Uploading {len(documents)} documents at once...", flush=True)
            uploads = await upload_all(client, pack, documents, args.upload_timeout)
            t_uploaded = time.monotonic()
            starts = [u.pop("startedAt") - t0 for u in uploads]
            accepted = [u for u in uploads if u["httpStatus"] == 201 and u["id"]]
            report["uploads"] = {
                "accepted": len(accepted), "rejected": len(uploads) - len(accepted),
                "clientTimeoutSeconds": args.upload_timeout,
                "httpStatuses": dict(Counter(str(u["httpStatus"]) for u in uploads)),
                "allStartedWithinSeconds": round(max(starts) - min(starts), 3),
                "lastResponseAfterSeconds": round(t_uploaded - t0, 2),
                "requestSeconds": summary([u["seconds"] for u in uploads]),
                "dispatchAcceptedAtUpload": sum(1 for u in accepted if u.get("dispatchAccepted")),
                "errors": [dict(u) for u in uploads if u["httpStatus"] != 201],
            }
            print(f"Uploads: {len(accepted)} accepted (HTTP 201), {len(uploads) - len(accepted)} without a 201 in "
                  f"{report['uploads']['lastResponseAfterSeconds']} s", flush=True)
        ids = {u["id"]: u for u in uploads if u["id"]}
        # A request that timed out on the client (no HTTP status) may still have been stored by the server.
        # Such documents are found among this company's documents by the SHA-256 of their stored file
        # (GET /api/documents/{id}/file; the app renames a document once it has read it, so the file name is not
        # a reliable key) and tracked too. An HTTP error (4xx/5xx) is final and is not looked for.
        unresolved = {hashlib.sha256((pack / u["file"]).read_bytes()).hexdigest(): u
                      for u in uploads if not u["id"] and u["httpStatus"] is None}
        hashed = set()
        memory, statuses, deadline = [], {}, t0 + args.timeout_minutes * 60
        drained_at = None
        while True:
            current_mb, peak_mb = peak_memory_mb(args.server_pid)
            if current_mb:
                memory.append({"t": round(time.monotonic() - t0, 1), "mb": round(current_mb, 1)})
            response = await client.get("/api/documents")
            response.raise_for_status()
            everything = response.json()
            for doc in everything:
                if not unresolved or doc["id"] in ids or doc["id"] in hashed:
                    continue
                created = datetime.fromisoformat(doc["createdAt"]) if doc.get("createdAt") else None
                if not args.observe and not (created and created >= run_started - timedelta(seconds=5)):
                    continue
                stored = await client.get(f"/api/documents/{doc['id']}/file")
                if stored.status_code != 200:
                    continue
                hashed.add(doc["id"])
                upload = unresolved.pop(hashlib.sha256(stored.content).hexdigest(), None)
                if upload:
                    upload["id"] = doc["id"]
                    upload["storedWithoutClientResponse"] = not args.observe
                    ids[doc["id"]] = upload
            listed = [d for d in everything if d["id"] in ids]
            statuses = {d["id"]: d for d in listed}
            waiting = [d for d in listed if d["status"] in WAITING]
            missing = [i for i in ids if i not in statuses] + list(unresolved)
            counts = Counter(d["status"] for d in listed)
            print(f"  {time.monotonic() - t0:7.1f} s  {dict(counts)}  tracked={len(ids)}  missing={len(missing)}",
                  flush=True)
            if not waiting and not missing:
                drained_at = time.monotonic()
                break
            if time.monotonic() > deadline:
                break
            await asyncio.sleep(args.poll_seconds)
        _, peak_mb = peak_memory_mb(args.server_pid)
        terminal = [d for d in statuses.values() if d["status"] not in WAITING]
        first_created = min((datetime.fromisoformat(d["createdAt"]) for d in statuses.values()), default=None)
        last_result = max((datetime.fromisoformat(d["updatedAt"]) for d in terminal), default=None)
        report["drain"] = {
            "allTerminal": drained_at is not None,
            "secondsFromFirstUpload": None if args.observe else round((drained_at or time.monotonic()) - t0, 1),
            # Server clock: first stored upload to the last document's final status (valid in observe mode too,
            # as long as nobody edited the documents in between).
            "serverSecondsFirstStoredToLastResult": round((last_result - first_created).total_seconds(), 1)
            if drained_at is not None and first_created and last_result else None,
            "timeoutMinutes": args.timeout_minutes,
            "tracked": len(ids),
            "storedWithoutClientResponse": sum(1 for u in ids.values() if u.get("storedWithoutClientResponse")),
            "finalStatuses": dict(Counter(d["status"] for d in statuses.values())),
            "notFound": [u["file"] for u in unresolved.values()],
            "stillWaiting": [i for i, d in statuses.items() if d["status"] in WAITING],
        }
        done = [d for d in statuses.values() if d["status"] not in WAITING and d["status"] != "FAILED"]
        report["processingSeconds"] = summary([d.get("seconds") for d in done])
        report["memory"] = {"idleMb": report.pop("memoryIdleMb"),
                            "peakWorkingSetMb": round(peak_mb, 1) if peak_mb else None,
                            "maxSampledMb": max((m["mb"] for m in memory), default=None), "samples": memory}

        workload = (await client.get("/api/reports/workload")).json()
        exceptions = (await client.get("/api/exceptions")).json()
        ours = [d for d in workload.get("documents", []) if d["id"] in ids]
        checked = [d for d in ours if d.get("firstPassException") is not None]
        flagged = [d for d in checked if d["firstPassException"]]
        by_doc = {}
        for row in exceptions:
            if row["documentId"] in ids:
                by_doc.setdefault(row["documentId"], []).append(row)
        report["firstPass"] = {
            "definition": workload.get("definitions", {}).get("firstPass"),
            "checked": len(checked), "exceptions": len(flagged),
            "rate": round(len(flagged) / len(checked) * 100, 1) if checked else None,
            "excluded": len(ours) - len(checked), "companyOverall": workload.get("overall", {}).get("firstPass"),
        }
        codes = Counter()
        for doc in flagged:
            for code in {row["type"] for row in by_doc.get(doc["id"], [])}:
                codes[code] += 1
        report["exceptionCodes"] = dict(codes.most_common())
        report["exceptionRouting"] = {
            "exceptionDocuments": len(flagged),
            "withOpenExceptionRow": sum(1 for d in flagged if any(r["status"] != "RESOLVED" for r in by_doc.get(d["id"], []))),
            "withReason": sum(1 for d in flagged if by_doc.get(d["id"]) and all(r["message"] for r in by_doc[d["id"]])),
            "inExceptionStatusNow": sum(1 for d in flagged if statuses.get(d["id"], {}).get("status") == "EXCEPTION"),
        }
        report["documents"] = [{
            "pack": ids[i]["document"], "kind": ids[i]["kind"], "file": ids[i]["file"], "id": i,
            "status": statuses.get(i, {}).get("status"), "detectedKind": statuses.get(i, {}).get("kind"),
            "seconds": statuses.get(i, {}).get("seconds"),
            "firstPass": next((d["firstPassStatus"] for d in ours if d["id"] == i), None),
            "exceptions": [{"type": r["type"], "severity": r["severity"], "status": r["status"], "message": r["message"]}
                           for r in by_doc.get(i, [])],
        } for i in ids]
    report["finishedAt"] = datetime.now(timezone.utc).isoformat()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("uploads", "drain", "processingSeconds", "firstPass", "exceptionCodes",
                                             "exceptionRouting")} | {"memory": {k: v for k, v in report["memory"].items()
                                                                                 if k != "samples"}}, indent=1, default=str))
    print(f"Report: {out}")
    complete = report["drain"]["allTerminal"] and report["drain"]["tracked"] == len(documents)
    return 0 if complete else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8791")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password-env", default="LOADTEST_PASSWORD")
    parser.add_argument("--pack", required=True, help="company pack folder (ai/synthetic/company_pack.py output)")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--smtp-sink", help="host:port of a local SMTP listener for the emailed sign-in code")
    parser.add_argument("--server-pid", type=int, help="backend process id, for memory readings")
    parser.add_argument("--timeout-minutes", type=float, default=30)
    parser.add_argument("--upload-timeout", type=float, default=120, help="client timeout per upload request, seconds")
    parser.add_argument("--observe", action="store_true",
                        help="do not upload: track the pack documents an earlier run stored in this company")
    parser.add_argument("--poll-seconds", type=float, default=5)
    parser.add_argument("--out", default=f"runs/load-test-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
    return asyncio.run(run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
