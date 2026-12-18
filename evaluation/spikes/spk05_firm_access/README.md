# SPK-05 · One user, several companies (spike)

Throwaway prototype. The application never imports anything in this folder. The result and the
recommendation are in [docs/spikes/SPK-05.md](../../../docs/spikes/SPK-05.md).

| File | What it does |
|---|---|
| `firm_access.py` | The prototype: two spike tables (`spk05_firm_assignments`, `spk05_active_company`), a wrapped `session_user` that sets the company from the session's active company, and a switch route. |
| `run_spike.py` | Seeds a firm user assigned to two of three companies, checks the prototype, then calls every registered route with the third company's identifiers and looks for that company's data in each answer. |
| `static_audit.py` | Reads the route table and source: routes that take a company from a request field, handlers with no session lookup, fail-open `IS NULL OR tenant_id` queries, and handlers that reuse a row's `tenant_id`. |
| `results/` | `summary.json`, `walk.json` and `static_audit.json` from the run recorded in the spike page. No response body is stored. |

## Running it

Only on a throwaway PostgreSQL on your own machine (the harness stops unless `DATABASE_URL` is a loopback
address and `APP_ENV=development`). The run recorded in the spike page used PostgreSQL 18 on
`127.0.0.1:55441`, made with `initdb` in a scratch folder and deleted afterwards.

```powershell
# a throwaway cluster (any free port)
& "C:\Program Files\PostgreSQL\18\bin\initdb.exe" -D $env:TEMP\spk05\pgdata -U postgres -A scram-sha-256 --pwprompt
& "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" -D $env:TEMP\spk05\pgdata -o "-p 55441 -c listen_addresses=127.0.0.1" -l $env:TEMP\spk05\pg.log start
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -h 127.0.0.1 -p 55441 -U postgres spk05

# environment for this shell only (AUTH_SECRET: any random 32+ characters, never a real one)
$env:DATABASE_URL = "postgresql://postgres:<password>@127.0.0.1:55441/spk05"
$env:APP_ENV = "development"; $env:S3_BUCKET = ""; $env:AI_EXTRACTION = "off"; $env:QUEUE_BACKEND = "inline"
$env:AUTH_SECRET = (.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))")

# three synthetic companies
.venv\Scripts\python services\admin\manage.py migrate
.venv\Scripts\python services\admin\manage.py seed-knt
.venv\Scripts\python services\admin\manage.py seed-company --company TKK
.venv\Scripts\python services\admin\manage.py seed-company --company EHB

# the spike
.venv\Scripts\python evaluation\spikes\spk05_firm_access\static_audit.py
.venv\Scripts\python evaluation\spikes\spk05_firm_access\run_spike.py --a KNT --b TKK --c EHB

# afterwards
& "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" -D $env:TEMP\spk05\pgdata stop
Remove-Item -Recurse -Force $env:TEMP\spk05
```

The firm user is `spk05.firm.user@example.test` (a reserved domain). It is created with no usable password;
the harness signs it in by writing a web session row and the access cookie, exactly as sign-in does.
