# OPS-05 · Staging stack ready for Oracle's Arm server and UAT

It carries on [OPS-01](OPS-01-staging.md), whose image had never run on Arm. The guide for people who run the stack is
[docs/DEPLOY_STAGING.md](../DEPLOY_STAGING.md), sections 9 to 11.

## Package text (coordinator's brief for round 17, 24 December 2026, shortened)

- Goal: the compose stack runs AccordAI on Oracle's free Arm server (1 OCPU, 6 GB, Ubuntu 24.04) for staging and UAT, with
  synthetic data only. The live site is not part of this package: no live profile, no encrypted database link, no change to
  `render.yaml`, Render, Neon or Vercel.
- Build: prove the image on Arm; pass the settings the stack leaves out (`AGENTS`, `MAIL_INTAKE`), off by default, with a
  test that compares them with `render.yaml`; make a public address safe; limit logs, restart after a reboot, set up the
  host; a nightly copy stored elsewhere, off until Jonathan supplies the settings; one command to update and one to go back.
- Done when: the smoke test passes on Arm, with memory and seconds per scan beside OPS-01's numbers; agents and email intake
  are switched on by settings alone and are off without them; a public address refuses localhost origins and sends HSTS while
  a laptop run still works; an update and a rollback keep the data; a copy restores into an empty database with equal row
  counts; anything that needs the real server is a checklist, never reported as tested.

## What was built

| File | What it is for |
|---|---|
| `security/public_site.py`, `main.py` | Decides whether the address is public, and refuses weak settings when it is |
| `deploy/compose.yaml`, `deploy/staging.env.example` | The missing settings, log limits, and the two backup services (profile `backup`) |
| `deploy/host-setup.sh` | Prepares an Ubuntu 24.04 server |
| `deploy/release.sh` | `update` and `rollback` |
| `deploy/backup.sh`, `deploy/backup/` | The nightly encrypted copy |
| `deploy/build-smoke.sh` | OPS-01's smoke test for Linux |
| `tests/acceptance/staging_stack/`, `.github/workflows/staging-stack.yml` | The whole server life on a real Arm machine, on every change to these files |
| `tests/unit/ops/test_staging_operations.py`, `tests/unit/security/test_public_site.py` | The rules that need no container |

## Decisions made while building

1. **Arm is proved on GitHub's own Arm machine**, not by emulation. It is
   [free for public repositories](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), and this
   repository is public. An Intel machine of the same service runs the same steps beside it.
2. **The address decides, not a switch.** Compose already knows the host name and the address the proxy listens on, and now
   tells the API (`PUBLIC_SITE`, `PUBLIC_BIND`). If either reaches beyond the machine, the site is public. Nobody can forget
   a second setting. Render sets neither, so the live site behaves as before.
3. **`APP_ENV` stays `test`.** `production` demands a bucket and an encrypted database link, which one machine does not have.
   A public address therefore gets the browser rules and the start checks of production, except those two.
   The database is reachable only on the stack's internal network.
4. **A rollback keeps the newer database.** Migrations only add, so older code runs on it. Restoring the dump instead would
   lose what people entered since the update. The dump is kept for the case where the data itself is wrong.
5. **The copy has two halves.** One container reads the data and has no way out to the internet. The other uploads the
   encrypted files and has no database password. The server holds only OPS-03's public key.
6. **`host-setup.sh` opens ports 80 and 443 in the machine's own firewall.** Oracle's Ubuntu images accept only SSH
   ([Oracle's article](https://blogs.oracle.com/developers/enabling-network-traffic-to-ubuntu-images-in-oracle-cloud-infrastructure)).
   Docker's published ports pass that list by another route, but the script does not rely on it. It only adds rules that
   accept. It never uses UFW, nor `iptables-restore`, which would drop Docker's rules.
7. **Disk use has limits** (guide, section 9). An update removes only the image it replaced two versions ago, never a prune.
8. **The rule can only make things stricter.** Every condition is "production or public", and production's own start
   checks do not look at the new variables.

## Settings: Render beside the stack

`tests/unit/ops/test_staging_operations.py` compares every variable in `render.yaml` with the compose file. It fails when a
new one is neither passed nor explained.

**Added** (all off or empty by default): `AGENTS`, `MAIL_INTAKE`, `MAIL_INTAKE_ADDRESS`, `MAIL_INTAKE_PASSWORD`,
`EMAIL_ALLOWLIST`, `BREVO_FROM_NAME`, `LOG_LEVEL`, and the queue and AI limits, which have Render's values.

**Different on purpose:** `APP_ENV`, `S3_BUCKET`, `DOCUMENT_STORAGE_PATH`, `AI_EXTRACTION`, `AI_PROVIDERS`, `AI_MODEL`,
`AI_BASE_URL`, `EMAIL_PROVIDER`.

**Left out:**

| Settings | Why |
|---|---|
| `DOCLING_*`, `RAPIDOCR_*`, `IMAGE_OCR_*`, `REDIS_URL`, `RQ_*` and similar | Read only by the Docling reader, the image reader or the Redis worker, which are not in the image |
| `QWEN_*`, `OLLAMA_*`, `DASHSCOPE_*` | Older model paths, off on Render too |
| `AI_GEMINI_*`, `AI_QWEN_*`, `AI_OPENROUTER_*`, other provider keys | `AI_MODEL`, `AI_BASE_URL` and `AI_API_KEY` name the one provider |
| `S3_*`, `AWS_*` | Files stay on the server |
| `SMTP_*`, `EMAIL_FROM` | Email goes through Brevo |
| `PGHOST*`, `PGSERVICE` | The database is the `db` container |
| `QUEUE_TENANT_ID`, `QUEUE_OWNER_ID` and similar | Narrow the queue on a laptop; empty on Render |
| `CLAMAV_SOCKET` | No scanner in the stack |
| `ENABLE_SHARE_LINKS`, `ENABLE_MYINVOIS_PREP`, `ENABLE_DEMO_ACCOUNTS`, `UAT_TEST_*` | Off on Render, and off when unset |
| `APP_PUBLIC_URL`, `FRONTEND_URL`, `DEFAULT_CURRENCY`, `DB_POOL_SIZE` | Empty on Render |
| `JWT_SECRET`, `PYTHON_VERSION` | Not read by the application |

## How it was checked

### Arm smoke test

[Run 51488858119](https://github.com/2RoR2/Accounting_Intelligence_Backend/actions/runs/51488858119), 24 December 2026,
commit 24be2d8. The two made-up scans are OPS-01's, and both totals were read correctly every time.

| 512 MB, 0.5 CPU, one run each | Laptop, Intel (OPS-01) | GitHub, Intel type | GitHub, **Arm** |
|---|---|---|---|
| API at rest | 95.5 MB | 101.5 MB | **100.4 MB** |
| Picture (PNG) | 270.5 MB, 6.3 s | 293.5 MB, 5.8 s | **281.2 MB, 6.3 s** |
| Scanned PDF | 258.5 MB, 6.4 s | 281.9 MB, 5.3 s | **271.3 MB, 6.3 s** |
| Kernel's own peak | 222 MB | 224 MB | **226 MB** |
| Killed for memory, restarts | None | None | **None** |

| 1 CPU (Oracle's size), no memory limit, three runs | GitHub, Intel type | GitHub, **Arm** |
|---|---|---|
| Picture (PNG) | 292.0 to 297.8 MB, 3.3 s | **274.0 to 289.3 MB, 3.2 s** |
| Scanned PDF | 286.0 to 287.0 MB, 2.7 to 3.3 s | **272.1 to 275.0 MB, 3.2 s** |

On both GitHub machines the image built in 28 s and started with its migrations in 22 s at 0.5 CPU (12 to 13 s at 1 CPU).
Those machines have 4 CPUs for the build, so expect Oracle to need longer.

### The server's life on Arm, end to end

[Run 51491723694](https://github.com/2RoR2/Accounting_Intelligence_Backend/actions/runs/51491723694), 24 December 2026, on
GitHub's Arm machine with ports 80 and 443 and a made-up public name. `tests/acceptance/staging_stack/run.sh` took 280 s.

| Check | Result |
|---|---|
| Public address | HSTS is sent, http goes to https, localhost and private origins get no CORS header and 403, the website's origin works |
| Weak public start (`http://localhost:3000` as the website) | Refused at start, naming `FRONTEND_ORIGINS` |
| Agents and email intake | Off by default, on by two settings, off again. Only the switches were read: no mailbox or model was used |
| Failed database dump | The update stopped and said so; commit, image and dump folder unchanged |
| Update, then rollback after new data was added | 19 s and 16 s; equal counts in five tables and equal checksums of every stored file |
| Docker restarted | The site came back by itself with the same counts |
| Nightly copy | Off by default. When on: four files in a test bucket, 5 s |
| OPS-03's restore drill on that copy, into an empty database | All 120 tables equal, 311 rows, 3 s |
| Everything removed, then restored as the guide says | Equal counts in five tables, and equal checksums of every stored file |
| Host set-up with firewall rules like Oracle's | Port 80 was closed before and open after; a second run changed no firewall rule; the SSH rule is still there; the site answered a second network |

The data is small: four made-up documents. The times say little about a full server.

### The live site does not change

`main.py` from `features` and from this branch answered the same questions (CORS for three origins, a write from each,
HSTS, the API pages) with neither new variable set. All five environments gave equal answers: production, production on
Render, development, test, and none. `tests/unit/security/test_public_site.py` keeps the expected answers, and also makes a
real start on a public address, on a laptop address and with weak settings.

## Not tested

- **Oracle's own server.** GitHub's Arm processor (Neoverse N2) is not Oracle's. Its speed, and a build with 1 CPU, are unknown.
- A real certificate, public DNS and Oracle's network rules. The test signs its own certificate.
- Oracle's real firewall file. The test wrote one after Oracle's article.
- Installing Docker with `host-setup.sh`: the test machine already had it. A real restart: only Docker was restarted.
- A real bucket. The test bucket accepts any key, so signing in to a provider is unproven.
- A real mailbox, model or email.
- One early run failed because port 443 was already in use on GitHub's machine. It did not happen again, and the cause is
  unknown. The test now prints what holds the port.

## Known limits

- Nobody is told when a nightly copy fails. The guide says where to look.
- The dumps that an update leaves on the server are not encrypted.
- The operating system packages in the backup image have no pinned version. Its base image is pinned.

## For the coordinator: what only the real server can prove

1. The network rules open 80 and 443 to everyone, and 22 only to Jonathan's address.
2. Jonathan has chosen a host name (guide, section 9), and it points at the server.
3. `host-setup.sh` finishes, a second SSH window can sign in, and a password is refused.
4. `sudo iptables -S INPUT` shows 22, 80 and 443 before the REJECT rule.
5. `API_CPUS=1 bash deploy/build-smoke.sh` passes. Note the build time, memory and seconds per scan.
6. `https://<name>/api/ready` answers from another network with a valid certificate, and the outside check (section 6) is green.
7. After `sudo reboot`, the site comes back by itself and port 80 still answers from outside.
8. One `update` and one `rollback` with demo data keep the row counts.
9. After Jonathan fills in the backup settings: one copy by hand, then the restore drill on a computer that has the private key.
10. The next morning, `systemctl status accordai-backup.service` shows a successful copy.
11. After a week: `df -h /` and `docker system df`.
