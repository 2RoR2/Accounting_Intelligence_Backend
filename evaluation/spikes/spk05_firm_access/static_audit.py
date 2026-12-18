"""SPK-05 static audit: where each registered route takes its company from.

Reads the application's route table and source; touches no database. Run from the repository root:

    .venv\\Scripts\\python evaluation\\spikes\\spk05_firm_access\\static_audit.py

Writes ``results/static_audit.json``. Four lists:

1. ``request_field``: a path, query or body field named for a company (``tenant_id``, ``tenantId``,
   ``company*``) that the handler reads.
2. ``no_session_lookup``: handlers whose own body never asks who is signed in (no ``require_workspace_user``,
   ``session_user`` or one of the per-module wrappers around them). They either take no company at all,
   or take it from something else (an email address, a one-time token, a share link). Each is classified
   by hand in docs/spikes/SPK-05.md.
3. ``fail_open_queries``: SQL that reads ``(%s IS NULL OR tenant_id = %s)``. With a company of ``None``
   these return every company's rows. Today only a Super Admin outside a support session has ``None``;
   in firm mode a user with no active company would too, unless the sign-in dependency refuses first.
4. ``company_from_row``: handlers that re-read ``tenant_id`` from a row they loaded, for use in later
   queries. Safe only when that row was itself loaded with the session's company; the walk tests it.
"""
from __future__ import annotations

import ast
import inspect
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

COMPANY_FIELD = re.compile(r"^(tenant|company)(_?id|_?code)?$", re.IGNORECASE)
SESSION_CALLS = ("require_workspace_user", "session_user", "erp_user", "_user(", "_assistant_user", "_demo_user",
                 "_tenant(", "_require_user", "_workspace_user")
# Helpers that take the request and call one of the above first (each checked by reading it; file:line in
# docs/spikes/SPK-05.md). A handler that only delegates to one of these still takes its company from the session.
SESSION_HELPERS = ("_authorised_document(", "_report(", "_respond(", "_upload(", "_set_active(",
                   "decide_reconciliation(", "code_bank_transaction(")
FAIL_OPEN = re.compile(r"IS NULL OR [a-z_]*\.?tenant_id", re.IGNORECASE)
ROW_TENANT = re.compile(r"\b(?!user\b|admin\b|actor\b|requester\b|scoped\b|current\b|session\b|support\b)"
                        r"([a-z_]+)\[[\"']tenant_id[\"']\]")


def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def enclosing_functions(path):
    """(start, end, name) of every function in a file."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return [(n.lineno, n.end_lineno, n.name) for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def function_at(functions, line):
    inside = [f for f in functions if f[0] <= line <= f[1]]
    return min(inside, key=lambda f: f[1] - f[0])[2] if inside else None


def run():
    import os
    os.environ.setdefault("APP_ENV", "development")
    from fastapi.routing import APIRoute

    import main as api

    routes = [r for r in api.app.routes if isinstance(r, APIRoute)]
    by_function = {}
    request_field, no_session = [], []
    for route in routes:
        wrapper = route.endpoint
        fn = inspect.unwrap(wrapper)
        source = inspect.getsource(fn) + (inspect.getsource(wrapper.__code__) if wrapper is not fn else "")
        file, line = rel(inspect.getsourcefile(fn)), inspect.getsourcelines(fn)[1]
        where = f"{file}:{line}"
        for method in sorted(route.methods):
            label = f"{method} {route.path}"
            by_function.setdefault((file, fn.__name__), []).append(label)
            fields = [("path", p.name) for p in route.dependant.path_params if COMPANY_FIELD.match(p.name)]
            fields += [("query", p.name) for p in route.dependant.query_params if COMPANY_FIELD.match(p.name)]
            for body in route.dependant.body_params:
                model_fields = getattr(body.type_, "model_fields", {}) or {}
                fields += [("body", f"{body.type_.__name__}.{n}") for n in model_fields if COMPANY_FIELD.match(n)]
            if fields:
                request_field.append({"route": label, "source": where, "fields": fields})
            if not any(call in source for call in SESSION_CALLS):
                via = [h.rstrip("(") for h in SESSION_HELPERS if h in source]
                no_session.append({"route": label, "source": where, "delegates_to": via})

    fail_open, from_row = [], []
    for path in sorted({*ROOT.joinpath("services", "routes").rglob("*.py"), ROOT / "main.py"}):
        text = path.read_text(encoding="utf-8")
        functions = enclosing_functions(path)
        for number, line in enumerate(text.splitlines(), 1):
            if FAIL_OPEN.search(line):
                name = function_at(functions, number)
                fail_open.append({"source": f"{rel(path)}:{number}", "function": name,
                                  "routes": by_function.get((rel(path), name), [])})
            for match in ROW_TENANT.finditer(line):
                name = function_at(functions, number)
                from_row.append({"source": f"{rel(path)}:{number}", "function": name, "row": match.group(1)})

    result = {"registered_route_methods": sum(len(r.methods) for r in routes),
              "request_field": request_field, "no_session_lookup": no_session,
              "fail_open_queries": fail_open, "company_from_row": from_row}
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / "static_audit.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({"registered_route_methods": result["registered_route_methods"],
                      "request_field": request_field,
                      "no_session_lookup": len(no_session),
                      "no_session_lookup_not_delegating": [x for x in no_session if not x["delegates_to"]],
                      "fail_open_queries": len(fail_open),
                      "company_from_row": len(from_row)}, indent=1))


if __name__ == "__main__":
    run()
