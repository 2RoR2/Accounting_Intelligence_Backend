"""SPK-01 harness: build the evidence pack for one KNT bank reconciliation and measure it.

Run from the repository root, against a PostgreSQL server on your own machine (README.md says how):

    .venv\\Scripts\\python evaluation\\spikes\\spk01_evidence_pack\\run_spike.py --admin-url postgresql://postgres@127.0.0.1:5433/postgres

It refuses any address that is not 127.0.0.1 or localhost. It creates a throwaway database on that server, loads the
schema, seeds the fictional KNT demo books and a synthetic 500-line company, builds the packs, measures them, writes
the results beside this file and drops the database. Nothing is posted, approved or sent; no model is called.

The four measures (plan section 9, SPK-01):
1. every figure in the pack equals the report's, checked by code (verify.py);
2. a teammate re-performs the reconciliation from the pack alone in 10 minutes: needs a person, NOT done here;
3. the pack builds in under 5 seconds for 500 bank lines (median and worst of the runs, read and build together);
4. a second run gives identical bytes (PDF and workbook, from a fresh connection and a fresh read).
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import statistics
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESULTS = HERE / "results"
KNT_MONTH = "2026-11"
LIMIT_SECONDS = 5.0


def _refuse_remote(url):
    host = urlsplit(url).hostname
    if host not in ("127.0.0.1", "localhost"):
        sys.exit(f"Refusing to run: the admin URL must point at 127.0.0.1 or localhost, not {host!r}.")


def _environment(target, scratch):
    """The application settings for this process only, set before the application is imported."""
    os.environ.update(DATABASE_URL=target, APP_ENV="development", S3_BUCKET="", DB_POOL_SIZE="0",
                      AUTH_SECRET=secrets.token_urlsafe(48), DOCUMENT_STORAGE_PATH=str(scratch / "objects"),
                      AI_EXTRACTION="off", QUEUE_BACKEND="inline")
    os.environ.pop("TEST_DATABASE_URL", None)


def build_once(target, tenant, as_of, ref=None):
    """One read of the books (one read-only snapshot) and one pack. Returns the snapshot, pack and timings."""
    import psycopg
    from pack import build_pack, snapshot
    from psycopg.rows import dict_row

    started = time.perf_counter()
    with psycopg.connect(target, row_factory=dict_row) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snap = snapshot(db, tenant, as_of, ref)
        read = time.perf_counter() - started
        cpu = time.process_time()
        pack = build_pack(snap)
        cpu = time.process_time() - cpu
    total = time.perf_counter() - started
    # Wall-clock seconds are the measure; the build's CPU seconds show how much of a slow run was a busy machine.
    return snap, pack, {"readSeconds": round(read, 4), "buildSeconds": round(total - read, 4),
                        "buildCpuSeconds": round(cpu, 4), "totalSeconds": round(total, 4)}


def measure(target, tenant, as_of, label, runs):
    from verify import check

    snap, pack, first = build_once(target, tenant, as_of)
    figures = check(snap, pack.pdf, pack.xlsx)
    timings = [first]
    second = None
    for _ in range(max(1, runs - 1)):
        again_snap, again, timing = build_once(target, tenant, as_of)
        timings.append(timing)
        second = second or (again_snap, again)
    again_snap, again = second
    totals = [t["totalSeconds"] for t in timings]
    s = snap["report"]["summary"]
    return pack, {
        "label": label, "company": snap["company"].get("name"), "asOf": str(as_of),
        "bankAccountRef": snap["report"]["bankAccountRef"], "statementLines": s["statementLines"],
        "bookEntries": len(snap["bookEntries"]), "exceptions": len(snap["report"]["statementOnly"]) + len(
            snap["report"]["bookOnly"]),
        "difference": str(s["difference"]), "reportChecksPassed": all(c["passed"] for c in snap["report"]["checks"]),
        "figures": {"compared": len(figures), "agree": sum(f["agrees"] for f in figures),
                    "disagree": [f for f in figures if not f["agrees"]]},
        "timing": {"runs": len(totals), "medianSeconds": round(statistics.median(totals), 4),
                   "worstSeconds": round(max(totals), 4),
                   "underLimit": sum(1 for t in totals if t < LIMIT_SECONDS),
                   "medianBuildCpuSeconds": round(statistics.median(t["buildCpuSeconds"] for t in timings), 4),
                   "worstBuildCpuSeconds": round(max(t["buildCpuSeconds"] for t in timings), 4), "each": timings},
        "identicalBytes": {"pdf": pack.pdf == again.pdf, "xlsx": pack.xlsx == again.xlsx,
                           "inputSnapshot": pack.input_sha256 == again.input_sha256,
                           "pdfSha256": pack.pdf_sha256, "xlsxSha256": pack.workbook_sha256,
                           "inputSha256": pack.input_sha256},
        "pageCount": 1,
    }, figures


def _render_png(pdf, path):
    try:
        import pypdfium2 as pdfium
        document = pdfium.PdfDocument(pdf)
        document[0].render(scale=1.6).to_pil().save(path)
        return True
    except (ImportError, OSError, RuntimeError, ValueError) as error:  # a convenience, not a measure
        print(f"Could not draw the page picture: {error}")
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--admin-url", default=os.getenv("SPIKE_ADMIN_URL"),
                        help="a loopback PostgreSQL URL the script may create and drop a database with")
    parser.add_argument("--runs", type=int, default=5, help="timed builds per company (default 5)")
    parser.add_argument("--keep", action="store_true", help="keep the throwaway database afterwards")
    args = parser.parse_args(argv)
    if not args.admin_url:
        sys.exit("Give --admin-url (or SPIKE_ADMIN_URL): a loopback PostgreSQL URL.")
    _refuse_remote(args.admin_url)

    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row

    name = "spk01_" + uuid4().hex[:12]
    target = urlsplit(args.admin_url)._replace(path="/" + name).geturl()
    scratch = Path(tempfile.mkdtemp(prefix="spk01_"))
    _environment(target, scratch)
    sys.path[:0] = [str(HERE), str(ROOT)]
    os.chdir(ROOT)
    with psycopg.connect(args.admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        from scale_seed import seed_scale

        import main as application  # noqa: F401
        from ai.synthetic.knt_pack import MONTHS
        from database.schema_compatibility import apply_migrations
        from services.admin.demo_company import _remote_destination
        from services.admin.knt_reset import reset
        from services.admin.knt_seed import locked_database

        if _remote_destination(target, os.environ):
            sys.exit("Refusing to run: the target database is not a local one.")
        print(f"Throwaway database {name}: loading the schema and seeding KNT (a few minutes) ...", flush=True)
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with locked_database() as connect:
            reset(connect, scratch / "pack", secrets.token_urlsafe(18))
        with psycopg.connect(target, row_factory=dict_row) as db:
            knt = db.execute("SELECT id FROM tenants WHERE tenant_code='KNT'").fetchone()["id"]
            scale, scale_as_of = seed_scale(db)

        knt_pack, knt_result, knt_figures = measure(target, knt, MONTHS[KNT_MONTH], f"KNT {KNT_MONTH}", args.runs)
        scale_pack, scale_result, scale_figures = measure(target, scale, scale_as_of, "synthetic 500 lines", args.runs)

        RESULTS.mkdir(exist_ok=True)
        (RESULTS / f"knt_{KNT_MONTH}_pack.pdf").write_bytes(knt_pack.pdf)
        (RESULTS / f"knt_{KNT_MONTH}_pack.xlsx").write_bytes(knt_pack.xlsx)
        (RESULTS / "scale_500_pack.pdf").write_bytes(scale_pack.pdf)
        _render_png(knt_pack.pdf, RESULTS / f"knt_{KNT_MONTH}_page.png")
        _render_png(scale_pack.pdf, RESULTS / "scale_500_page.png")
        (RESULTS / "figure_checks.json").write_text(json.dumps(
            {"knt": knt_figures, "scale500": scale_figures}, indent=1, default=str) + "\n", encoding="utf-8")
        measures = {
            "1_every_figure_equals_the_report": {
                "knt": f"{knt_result['figures']['agree']} of {knt_result['figures']['compared']}",
                "scale500": f"{scale_result['figures']['agree']} of {scale_result['figures']['compared']}",
                "met": not knt_result["figures"]["disagree"] and not scale_result["figures"]["disagree"]},
            "2_teammate_reperforms_in_10_minutes": {"met": None, "status": "not done: needs a person (README.md)"},
            "3_builds_under_5_seconds_for_500_lines": {
                "medianSeconds": scale_result["timing"]["medianSeconds"],
                "worstSeconds": scale_result["timing"]["worstSeconds"],
                "runsUnderLimit": f"{scale_result['timing']['underLimit']} of {scale_result['timing']['runs']}",
                "medianBuildCpuSeconds": scale_result["timing"]["medianBuildCpuSeconds"],
                "met": scale_result["timing"]["worstSeconds"] < LIMIT_SECONDS},
            "4_second_run_identical_bytes": {
                "knt": knt_result["identicalBytes"]["pdf"] and knt_result["identicalBytes"]["xlsx"],
                "scale500": scale_result["identicalBytes"]["pdf"] and scale_result["identicalBytes"]["xlsx"],
                "met": all(r["identicalBytes"][k] for r in (knt_result, scale_result) for k in ("pdf", "xlsx"))},
        }
        summary = {"measures": measures, "knt": knt_result, "scale500": scale_result,
                   "environment": {"python": sys.version.split()[0], "postgres": _server_version(target),
                                   "runs": args.runs}}
        (RESULTS / "summary.json").write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8")
        print(json.dumps(measures, indent=1))
        return 0 if all(m["met"] for k, m in measures.items() if m["met"] is not None) else 1
    finally:
        if not args.keep:
            with psycopg.connect(args.admin_url, autocommit=True) as admin:
                admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _server_version(target):
    import psycopg
    with psycopg.connect(target) as db:
        return db.execute("SHOW server_version").fetchone()[0]


if __name__ == "__main__":
    sys.exit(main())
