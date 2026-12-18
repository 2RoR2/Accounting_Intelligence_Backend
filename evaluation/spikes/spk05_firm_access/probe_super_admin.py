"""SPK-05 side probe: what a Super Admin reaches today, for SEC-03's design.

Not firm mode. The static audit found two kinds of route that do not take the company from the session: routes
with a ``tenant_id`` request field, and 26 data queries that read ``tenant_id IS NULL OR tenant_id = …``. This
probe calls them as a Super Admin twice, with no support session and with a support session for company A, and
reports whether company C's rows come back. Same database guard and fingerprint as ``run_spike.py``.

    .venv\\Scripts\\python evaluation\\spikes\\spk05_firm_access\\probe_super_admin.py --a KNT --b TKK --c EHB
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE))

import run_spike as walk  # same folder: guard, fingerprint and scanner

ADMIN_EMAIL = "spk05.super.admin@example.test"  # synthetic, reserved domain
PROBES = [  # (method, path, query) with {c} for company C's id
    ("GET", "/api/records/metadata", {"tenant_id": "{c}"}),
    ("GET", "/api/records/metadata", {}),
    ("GET", "/api/users", {"tenant_id": "{c}"}),
    ("GET", "/api/users", {}),
    ("GET", "/api/tenants", {}),
    ("GET", "/api/account-limit-requests", {}),
    ("GET", "/api/exceptions", {}),
    ("GET", "/api/audit", {}),
    ("GET", "/api/ai-audit", {}),
    ("GET", "/api/processing/jobs", {}),
    ("GET", "/api/processing/health", {}),
    ("GET", "/api/processing/metrics", {}),
    ("GET", "/api/processing/trends", {}),
    ("GET", "/api/documents", {}),
    ("GET", "/api/records", {}),
    ("GET", "/api/bank/transactions", {}),
    ("GET", "/api/bank/imports", {}),
    ("GET", "/api/bank/reconciliation/suggestions", {}),
]


def main_run(args):
    walk.guard_environment()
    import psycopg
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    import main as api

    url = os.environ["DATABASE_URL"]

    @contextmanager
    def connect():
        with psycopg.connect(url, row_factory=dict_row) as db:
            yield db

    with connect() as db:
        tenants = {r["tenant_code"]: r["id"] for r in db.execute("SELECT id, tenant_code FROM tenants").fetchall()}
        a, b, c = tenants[args.a], tenants[args.b], tenants[args.c]
        admin = db.execute("SELECT id FROM users WHERE email=%s", (ADMIN_EMAIL,)).fetchone() or db.execute(
            """INSERT INTO users(tenant_id,name,email,password_hash,role,status,must_change_password)
               VALUES (NULL,'SPK-05 Super Admin',%s,'!','super_admin','active',false) RETURNING id""",
            (ADMIN_EMAIL,)).fetchone()
        support = db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at,permission)
            VALUES (%s,%s,'SPK-05 probe',now()+interval '1 hour','READ_ONLY') RETURNING id""",
                             (admin["id"], a)).fetchone()["id"]
        session_id = str(uuid.uuid4())
        db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
            VALUES (%s,%s,%s,now()+interval '1 hour')""", (session_id, uuid.uuid4().hex, admin["id"]))
        ids, texts = walk.fingerprint(db, c, [a, b])
    scanner = walk.Scanner(ids, texts)
    client = TestClient(api.app, base_url="http://testserver.local", raise_server_exceptions=False)
    cookie = {"Cookie": f"{api.ACCESS}={api.create_access_token(str(admin['id']), session_id)}"}
    results = []
    passes = (("no support session", {}, False),
              ("support session for A", {"X-Support-Session": str(support)}, False),
              # main.py calls json.dumps in _audit_support_read (main.py:304) but never imports json, so every
              # support-session read of a protected path answers 503 today. This pass puts json into main's
              # namespace, in this process only, to show what the handlers do once that import is fixed.
              ("support session for A, json patched", {"X-Support-Session": str(support)}, True))
    for label, extra, patch_json in passes:
        if patch_json:
            api.json = json
        for method, path, query in PROBES:
            params = {k: v.format(c=c) for k, v in query.items()}
            r = client.request(method, path, params=params, headers={**walk.HEADERS, **cookie, **extra})
            hits, _ = scanner.scan(walk.decode_body(r), {str(c)} if params else set())
            results.append({"as": label, "method": method, "path": path, "query": {k: "C" for k in params},
                            "status": r.status_code, "C_identifiers_found": len(hits),
                            "C_sources": sorted({h["source"] for h in hits})})
    out = HERE / "results" / "super_admin_probe.json"
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    for row in results:
        print(f'{row["as"]:<36} {row["status"]} {row["method"]} {row["path"]} {row["query"] or ""} '
              f'C ids found: {row["C_identifiers_found"]} {row["C_sources"][:4]}')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--a", default="KNT")
    parser.add_argument("--b", default="TKK")
    parser.add_argument("--c", default="EHB")
    main_run(parser.parse_args())
