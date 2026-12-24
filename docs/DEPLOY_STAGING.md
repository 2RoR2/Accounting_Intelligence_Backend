# Staging host

How to run AccordAI's backend on a machine of our own, from the same image a server would run (OPS-01,
`docs/specs/OPS-01-staging.md`). The live demo stays on Render ([DEPLOY_UAT.md](DEPLOY_UAT.md)).

**Synthetic demo data only.** No real client document, name or bank statement goes on a staging host
(`docs/adr/0005-synthetic-data-only.md`). A staging host may be wiped at any time, and is copied elsewhere only when
section 11 is set up.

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
| [9. A server on the internet (Oracle)](#9-a-server-on-the-internet-oracle) | Setting up the UAT server |
| [10. Update, and go back](#10-update-and-go-back) | Each new version on that server |
| [11. The nightly copy, and putting it back](#11-the-nightly-copy-and-putting-it-back) | A server whose data matters |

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

On Linux without PowerShell, the same test (`SKIP_BUILD=1` uses the image already built):

```bash
API_MEMORY=512m API_CPUS=0.5 bash deploy/build-smoke.sh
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
sections 2 and 4. For a server on the internet, follow section 9 instead. Putting a server on the internet is Jonathan's
decision.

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

**Oracle's free Arm server:** section 9. Oracle may take back a server it considers idle, so expect to rebuild.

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

## 9. A server on the internet (Oracle)

For Ubuntu 24.04, on Arm or Intel. The size approved for UAT is Oracle's `VM.Standard.A1.Flex` with 1 OCPU, 6 GB of
memory and a 50 GB disk. The stack was tested on an Arm machine of GitHub's, not on Oracle's
([specs/OPS-05.md](specs/OPS-05.md)).

**Before you start**

- In Oracle's network rules, open ports 80 and 443 to everyone, and port 22 only to Jonathan's address.
- Point a host name at the server's address (the next table). Caddy cannot get its certificate before that works.
- Decide the website address that people will use. The website must send its requests to `https://<host name>`
  (`BACKEND_URL`).

**A host name and its certificate.** The stack refuses a bare IP address. Caddy gets the certificate by itself, free, from
Let's Encrypt. Jonathan chooses and registers the name:

| Option | Cost | Good to know |
|---|---|---|
| A name under a domain the team already has, such as `staging.<domain>` | Free | Best when there is one. Add one `A` record |
| **DuckDNS**, `<name>.duckdns.org` (recommended otherwise) | Free | Needs a sign-in at duckdns.org. Each name has its own certificate limit, because `duckdns.org` is on the [Public Suffix List](https://publicsuffix.org/list/) |
| `sslip.io` or `nip.io`, with the address inside the name | Free, no account | Not on that list, so everyone who uses the service shares one [certificate limit](https://letsencrypt.org/docs/rate-limits/). It may be used up on the day you need it |
| A domain of your own | Paid each year | Needed only when the address must look professional |
| No name, with a certificate for the IP address | Free | Let's Encrypt [offers these](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability.html) for about six days at a time. Not supported here: the address changes if the server is rebuilt |

**1. Get the code and prepare the server.** Sign in with your SSH key, then:

```bash
git clone --branch features https://github.com/2RoR2/Accounting_Intelligence_Backend.git
cd Accounting_Intelligence_Backend
cp deploy/staging.env.example ~/accordai-staging.env
sudo bash deploy/host-setup.sh ~/accordai-staging.env
```

`host-setup.sh` installs Docker and starts it at boot. It switches on automatic security updates (with a restart at 04:30
Malaysian time when one needs it), allows SSH by key only, limits the system log and Docker's build cache, and sets the
timer for the nightly copy. It stops without a change if your user has no SSH key, and it can be run again. **Keep this SSH
window open and test a second sign-in before you close it.** Then sign out and in, so `docker` works without `sudo`.

*The machine's own firewall.* Oracle says that its virtual machines accept
[only SSH by default](https://blogs.oracle.com/developers/enabling-network-traffic-to-ubuntu-images-in-oracle-cloud-infrastructure),
so a port must be open in Oracle's network rules **and** on the machine. The script adds ports 80 and 443 to the running rules and
to `/etc/iptables/rules.v4`, and keeps the old file as `rules.v4.before-accordai`. It removes no rule, so SSH stays open. Two
things to avoid:

- **UFW.** Oracle warns that it
  [might stop the server from starting](https://docs.oracle.com/en-us/iaas/Content/Compute/References/bestpracticescompute.htm).
- `iptables-restore` or `netfilter-persistent reload` while the stack runs. They drop Docker's own rules, and the site stops
  answering until `sudo systemctl restart docker`.

**2. Fill in the settings.** Jonathan opens `~/accordai-staging.env` on the server and enters the three secrets, made as in
section 2 and never the live ones. For a server on the internet, also set:

```text
ACCORDAI_BIND=0.0.0.0
ACCORDAI_HTTP_PORT=80
ACCORDAI_HTTPS_PORT=443
ACCORDAI_SITE_ADDRESS=staging.example.org
ACCORDAI_RESTART=unless-stopped
ACCORDAI_FRONTEND_ORIGINS=https://staging-app.example.org
ACCORDAI_FRONTEND_ORIGIN=https://staging-app.example.org
ACCORDAI_API_MEMORY=3g
ACCORDAI_DB_MEMORY=1g
```

`ACCORDAI_SITE_ADDRESS` is the name alone, without `https://`. Set `ACCORDAI_CLIENT_IP_SECRET` to the same value as in the
website's server settings, so sign-in limits see each person's own address.

**3. Test, start and check:**

```bash
API_CPUS=1 bash deploy/build-smoke.sh
docker compose --env-file ~/accordai-staging.env -f deploy/compose.yaml up -d --build --wait
curl https://staging.example.org/api/ready
```

Then load the demo companies and create the accounts (section 4), and set up the outside check (section 6).

**What a public address changes.** When the name or the listening address reaches beyond the machine, the API refuses
requests from `localhost` and private networks, and tells browsers to use HTTPS only (HSTS). It does not start with weak
settings. The log then says `Refusing to start on a public address:` and names each setting:

| Setting | Must be |
|---|---|
| `ACCORDAI_SITE_ADDRESS` | A public host name, with no `http://`, port or IP address |
| `ACCORDAI_FRONTEND_ORIGINS`, `ACCORDAI_FRONTEND_ORIGIN` | `https://` addresses that are not this machine or a private network |
| `ACCORDAI_AUTH_SECRET`, `ACCORDAI_TOTP_KEY`, `ACCORDAI_DB_PASSWORD` | At least 32, 32 and 16 characters, and all different |

**Agents and email intake for UAT.** Both are off. To switch them on, change these settings and run the `up` command again:

```text
ACCORDAI_AGENTS=on
ACCORDAI_MAIL_INTAKE=on
ACCORDAI_MAIL_INTAKE_ADDRESS=<a mailbox made for staging>
ACCORDAI_MAIL_INTAKE_PASSWORD=<its app password>
```

Email intake needs agents on as well ([MAIL_INTAKE.md](MAIL_INTAKE.md)). Never use the live mailbox: two systems would read
the same messages. Set `ACCORDAI_EMAIL_ALLOWLIST` to the testers' addresses, and nobody else gets real email.

**What fills the disk, and its limit:**

| What | Limit |
|---|---|
| Container logs | 30 MB for each container |
| System log | 200 MB |
| Docker's build cache | 5 GB (set only when the server has no `/etc/docker/daemon.json` yet) |
| AccordAI images | The current and the previous one |
| Dumps made by updates | The last three |
| Nightly copies on the server | One, and only if its upload failed |

An update also stops by itself when less than 5 GB is free. Nothing here limits the database, the uploaded files, or older
versions of the PostgreSQL and Caddy images, which change rarely.

**Each month,** look for `accordai-backup` failures (section 11), free disk space (`df -h /`), and a pending restart
(`/var/run/reboot-required`). Ubuntu updates itself. The pinned Docker images do not: they change with the repository.

## 10. Update, and go back

Both commands run in the repository folder on the server. The site is away for a short time while the containers restart.

```bash
bash deploy/release.sh update ~/accordai-staging.env
```

This saves the database on the server, builds the newest `features`, applies its migrations, starts it, and waits until it
is healthy. Add a tag or commit to the command to choose another version. If the database cannot be saved or the build
fails, the update stops, says so, and the old version stays. It removes only its own older image and never runs a prune.

```bash
bash deploy/release.sh rollback ~/accordai-staging.env
```

This starts the version before, without building. **Everything people entered stays**, including what they entered after the
update. Migrations only add, so the older version runs on the newer database (as in [RUNBOOK.md](RUNBOOK.md), section 7).
Running it again goes forward. Only one step back is kept.

If the data itself must go back, use the dump that the update saved in `~/accordai-staging.env.d`. The last three are kept.
**They are not encrypted**, and restoring one loses everything entered since: follow section 11 from step 3, with the dump as
`db.dump` and without the files.

## 11. The nightly copy, and putting it back

Every night at 03:00 Malaysian time the server makes two encrypted files, one with the database and one with the uploaded
files, and stores them in a bucket at another provider. The server holds only the public key, so it cannot read its own
copies.

**It is off until Jonathan sets it up:**

1. Use the key pair of [RUNBOOK.md](RUNBOOK.md), section 2, step 1. Turn the **public** key into one line:

   ```bash
   base64 -w0 accordai-backups-public.asc
   ```

2. Make a private bucket with a rule that deletes files after 14 days, and a key for that bucket only that can write and list
   but not delete (RUNBOOK, section 2). Do not put it at Oracle.
3. Fill in the `ACCORDAI_BACKUP_` settings on the server, then make one copy by hand:

   ```bash
   bash deploy/backup.sh ~/accordai-staging.env
   ```

Until every setting is there, the command names what is missing and stops without an error. **Nobody is told when a night
fails.** Look for it with:

```bash
systemctl status accordai-backup.service
journalctl -u accordai-backup.service --since -7d
```

**Check a copy** on Jonathan's own computer with the restore drill (RUNBOOK, section 5). It restores the database into an
empty one and compares every table.

**Put a copy back on a server.** The first two steps are on Jonathan's computer, because the private key never goes to a server:

1. Download both files and their `.sha256` files from the bucket, and check them with `sha256sum -c *.sha256`.
2. Open them, then copy `db.dump` and `files.tar` to the server's home folder with `scp`:

   ```bash
   gpg --decrypt accordai-<time>.tar.gpg | tar -xOf - db.dump > db.dump
   gpg --decrypt accordai-<time>.files.tar.gpg > files.tar
   ```

3. On the server, use the **same settings file** as before (the authenticator key must match). The database must be empty. On a
   server that still has data, `docker compose ... down --volumes` empties it: that deletes everything, so make a copy first.

   ```bash
   docker compose --env-file ~/accordai-staging.env -f deploy/compose.yaml up -d --wait db
   docker compose --env-file ~/accordai-staging.env -f deploy/compose.yaml exec -T db pg_restore -U accordai -d accordai --no-owner --exit-on-error < ~/db.dump
   docker compose --env-file ~/accordai-staging.env -f deploy/compose.yaml up -d --build --wait
   docker compose --env-file ~/accordai-staging.env -f deploy/compose.yaml exec -T api tar -C /app/storage -xf - < ~/files.tar
   ```

4. Check the site, then delete `db.dump` and `files.tar` from both machines.
