# Staging host

How to run AccordAI's backend on a machine of our own, from the same image a server would run (OPS-01,
`docs/specs/OPS-01-staging.md`). The live demo stays on Render ([DEPLOY_UAT.md](DEPLOY_UAT.md)).

**Synthetic demo data only.** No real client document, name or bank statement goes on a staging host
(`docs/adr/0005-synthetic-data-only.md`). A staging host is not backed up and may be wiped at any time.

| Section | When |
|---|---|
| [1. What runs](#1-what-runs) | First |
| [2. Start it on a laptop](#2-start-it-on-a-laptop) | Each test, UAT or demo session |
| [3. The 512 MB limit](#3-the-512-mb-limit) | To see how it behaves on Render |
| [4. Load the demo companies, and sign in](#4-load-the-demo-companies-and-sign-in) | Once per new database |
| [5. Build and test in one command](#5-build-and-test-in-one-command) | After a change to the image |
| [6. The outside uptime check](#6-the-outside-uptime-check) | Only for a server that is always on |
| [7. Move to another machine or account](#7-move-to-another-machine-or-account) | A lost server, a new account, or Oracle |
| [8. For SAIC: run the same image yourself](#8-for-saic-run-the-same-image-yourself) | Handover |

## 1. What runs

`deploy/compose.yaml` starts three containers, plus one that applies the database migrations and ends:

| Container | What it is | Reachable from |
|---|---|---|
| `proxy` | Caddy, HTTPS | `https://localhost:8443`, this machine only until you change it |
| `api` | This repository's `Dockerfile`; reads documents too | The proxy |
| `db` | PostgreSQL 16 | The API only |

The database, the uploaded files and the certificates are in Docker volumes and survive a restart. All three base
images are pinned by digest. Everything is free: no account, key or paid plan is needed.

The stack is separate from the development database in the root `docker-compose.yml`. The frontend is not part of it:
point a frontend at it with `BACKEND_URL`, and put the frontend's address in `ACCORDAI_FRONTEND_ORIGINS`.

You need Docker with Compose (tested with Docker 28.4 and Compose 2.39 only), about 1.5 GB of free memory and 5 GB of free disk space.

## 2. Start it on a laptop

1. Copy `deploy/staging.env.example` to a folder **outside** the repository, for example
   `C:\private\accordai-staging.env`.
2. Fill in the three required secrets, each with a different value from this command:

   ```powershell
   py -3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

3. From the repository root, start it:

   ```powershell
   docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml up -d --build --wait
   ```

4. Check it. The laptop signs its own certificate, which `--insecure` accepts:

   ```powershell
   curl.exe --insecure https://localhost:8443/api/ready
   ```

   The answer is `"status":"ready"`. `"database":"idle"` beside it is normal: nobody has signed in lately.

Stop it when the session ends; the data stays:

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml stop
```

On Linux the commands are the same, with a Linux path and `curl`.

If a required secret is missing, Compose stops and names it. Every setting starts with `ACCORDAI_`, so a live
`DATABASE_URL` or `AI_API_KEY` in your shell is never used. Model calls and email are off until you set them. Use
keys made for staging, never the live ones.

**The database password is fixed when the volume is first created.** If you change it in the file later, the API can
no longer sign in to the database.

## 3. The 512 MB limit

Set these two lines in the settings file, then run the `up` command again. `0` means no limit.

```text
ACCORDAI_API_MEMORY=512m
ACCORDAI_API_CPUS=0.5
```

That is the size of the Render plan. The reading settings are always the ones in `render.yaml`; a test compares them.
Swap is not allowed on top, so the API really does stop at 512 MB. Render itself runs the code without this image, so
this shows its memory limits, not Render's own build.

## 4. Load the demo companies, and sign in

**Loading a database other people use needs Jonathan's yes each time** ([WORLD_DATA.md](WORLD_DATA.md)).

See what would be loaded. This writes nothing:

```powershell
deploy\seed.ps1 -EnvFile C:\private\accordai-staging.env -Size demo
```

Load it. You type the last two options yourself, because the command treats every database outside its own container
as remote:

```powershell
deploy\seed.ps1 -EnvFile C:\private\accordai-staging.env -Size demo -Apply -AllowRemote -Database accordai
```

`-UploadSet <folder>` also writes the documents people upload by hand. On Linux without PowerShell:

```bash
docker compose --env-file ~/accordai-staging.env -f deploy/compose.yaml run --rm --no-deps tools \
  python services/admin/manage.py seed-world --size demo --apply --allow-remote --database accordai
```

**Signing in.** The loaded people have no password. Create the accounts you need; each command asks for a password:

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml run --rm --no-deps tools python services/admin/manage.py create-admin --name "Staging Admin" --email admin@example.test
```

Administrators use an authenticator app. Accountants get their code by email, so they can sign in only after
`ACCORDAI_EMAIL_PROVIDER` and a sender are set. The `tools` container has no route to the internet, so nothing you run
there can send an email or call a model.

## 5. Build and test in one command

```powershell
deploy\build-smoke.ps1 -ApiMemory 512m -ApiCpus 0.5
```

It checks free memory and disk space, builds the image, starts a throwaway stack with its own random secrets, uploads two
synthetic invoices that only OCR can read, checks the amounts, prints the memory and the time, and removes the stack. It
does not touch the real staging stack. Without the two options there is no memory limit. `-NoCache` rebuilds from
nothing, `-SkipBuild` uses the image already built.

On Linux without PowerShell, with the three secrets and `ACCORDAI_HTTPS_PORT=18443` set in the shell:

```bash
docker compose -p accordai-smoke -f deploy/compose.yaml up -d --build --wait
docker compose -p accordai-smoke -f deploy/compose.yaml run --rm --no-deps smoke
docker compose -p accordai-smoke down --volumes
```

## 6. The outside uptime check

A server that is meant to be always on needs a check from **another** machine, because a check on the server stops with
the server. The laptop is off most of the time, so it needs none.

**Nothing is switched on.** Jonathan chooses one:

| | GitHub Actions | UptimeRobot |
|---|---|---|
| Account | None new | A new free account |
| How often | Every 15 minutes as prepared; GitHub may start it late | Every 5 minutes on the free plan (plan 13.6; check the current terms) |
| Who is told | The person who last changed the schedule line, by email | The addresses in the account |
| Watch out | Runs from `main` only. Stops after 60 days without activity in a public repository | One more account to look after |

To use GitHub Actions:

1. In the repository's **Settings → Secrets and variables → Actions**, add the secret `STAGING_UPTIME_URL`, for example
   `https://staging.example.org`. It is a secret because this repository's logs are public.
2. Run **Actions → Staging uptime → Run workflow** once and read the result.
3. Remove the comment marks from the two `schedule` lines in `.github/workflows/staging-uptime.yml`, and merge that to
   `main`.
4. Stop the server on purpose, wait for the email, and start it again. Until someone has seen that email, the check is
   not proved.

For UptimeRobot, watch `https://<host>/api/ready` and look for the word `ready`.

Always use `/api/ready`. It answers 503 when the database was lost during use, and it never wakes an idle database.

The same check by hand, from any other machine:

```bash
UPTIME_URL=https://staging.example.org bash deploy/uptime-probe.sh
```

## 7. Move to another machine or account

The server holds nothing that cannot be made again from three things: this repository, the settings file and the seed.
Keep the settings file somewhere safe that is not the server.

**The usual way: rebuild.** On the new machine, install Docker, clone the repository, copy the settings file, then do
sections 2 and 4. For a server that is always on, change these settings:

```text
ACCORDAI_BIND=0.0.0.0
ACCORDAI_HTTP_PORT=80
ACCORDAI_HTTPS_PORT=443
ACCORDAI_SITE_ADDRESS=staging.example.org
ACCORDAI_RESTART=unless-stopped
```

The host name must already point at the server, and ports 80 and 443 must be open, or Caddy cannot get its certificate.
Open no other port except SSH. Putting a server on the internet is Jonathan's decision.

**To keep the data as well**, copy the database and the files. Set `$files` once, and stop uploads first:

```powershell
$files = "C:\private\staging-copy"
```

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml exec db pg_dump -U accordai -d accordai -Fc -f /tmp/accordai.dump
```

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml cp db:/tmp/accordai.dump $files\accordai.dump
```

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml run --rm --no-deps -v ${files}:/copy tools tar -C /app/storage -cf /copy/documents.tar .
```

On the new machine, with the **same settings file** (the authenticator key must match), before the first full start:

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml up -d --wait db
```

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml cp $files\accordai.dump db:/tmp/accordai.dump
```

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml exec db pg_restore -U accordai -d accordai --exit-on-error /tmp/accordai.dump
```

Then run the `up` command from section 2, and put the files back:

```powershell
docker compose --env-file C:\private\accordai-staging.env -f deploy/compose.yaml run --rm --no-deps -v ${files}:/copy tools tar -C /app/storage -xf /copy/documents.tar
```

**Oracle's free Arm server** (not done: no account exists). Every pinned base image is published for Arm, and
`requirements.lock` holds the Arm hashes. Nobody has built or run the image on Arm yet, so run section 5 there first.
Plan section 6.1 has the sign-up checklist: home region Singapore (Singapore), one try only. Ask for 1 OCPU and 4 to 6 GB.
Oracle may take back a server it considers idle, so expect to rebuild.

## 8. For SAIC: run the same image yourself

SAIC owns the production host after handover. The image is the one above; the settings around it change, because
production has stricter rules and the API refuses to start without them.

| | Staging (this guide) | Production |
|---|---|---|
| `APP_ENV` | `test` | `production` |
| Database | The `db` container | Your own PostgreSQL 16, backed up, with TLS. `DATABASE_URL` must allow `sslmode=require` |
| Uploaded files | A Docker volume | A private S3-compatible bucket: `S3_BUCKET`, `S3_ENDPOINT_URL`, `AWS_REGION` and a key for that bucket only |
| HTTPS | Caddy in the stack | Your own proxy or load balancer. It must set `X-Forwarded-For`; set `CLIENT_ADDRESS_PROXY_HOPS` to the number of proxies |
| Memory | Any | At least 512 MB; 1 GB or more if people upload long scanned bank statements |

1. Build the image once from the approved commit, `docker build -t accordai-api:<commit> .`, and keep it in your own
   registry.
2. Take the settings from `render.yaml`. It lists every variable the hosted system uses. Those marked `sync: false`
   are secrets or belong to your deployment: make new ones, and keep them in your secret store.
3. Apply the migrations with the same image, then start it:

   ```bash
   docker run --rm --env-file /secure/accordai.env accordai-api:<commit> python services/admin/manage.py migrate
   docker run -d --restart unless-stopped --env-file /secure/accordai.env -p 127.0.0.1:8000:8000 accordai-api:<commit>
   ```

4. Create the first administrator with `create-admin` (section 4), and check `/api/ready` through your proxy.
5. Set up backups and practise a restore ([RUNBOOK.md](RUNBOOK.md)), and an uptime check from outside (section 6).

Run one API container per database. Reading runs inside it, one document at a time.

This production set-up is written from the code's own start-up checks. It has not been run with this image. Real client
records need SAIC's decision on where they may be stored before any are loaded.
