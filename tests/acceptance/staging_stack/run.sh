#!/usr/bin/env bash
# The staging stack on a real Linux server, end to end (OPS-05). Run by .github/workflows/staging-stack.yml.
#
# It uses the real project name, ports 80 and 443, restarts Docker and changes the machine's SSH settings, so it runs
# only on a machine that is thrown away afterwards. Synthetic data only; no email, no model, no real address.
set -euo pipefail

if [[ "${GITHUB_ACTIONS:-}" != true && "${DISPOSABLE_MACHINE:-}" != yes ]]; then
  echo "Only for a disposable machine (GitHub Actions, or DISPOSABLE_MACHINE=yes)." >&2
  exit 1
fi
source_repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
STACK_TEST_DIR="$(mktemp -d "${RUNNER_TEMP:-/tmp}/stack.XXXXXX")"
export STACK_TEST_DIR
settings="$STACK_TEST_DIR/staging.env"
server="$STACK_TEST_DIR/server"
site=staging.example.test
export ACCORDAI_COMPOSE_EXTRA="$source_repo/tests/acceptance/staging_stack/extra.yaml"

step() { printf '\n=== %s (%s s)\n' "$1" "$SECONDS"; }
fail() { echo "FAILED: $*" >&2; exit 1; }
same() { [[ "$2" == "$3" ]] || fail "$1: expected [$2], found [$3]"; echo "ok: $1"; }
secret() { head -c 36 /dev/urandom | base64 | tr -d '\n'; }
compose() { docker compose --env-file "$settings" -f deploy/compose.yaml -f "$ACCORDAI_COMPOSE_EXTRA" "$@"; }
web() { curl --silent --insecure --max-time 20 --resolve "$site:443:127.0.0.1" --resolve "$site:80:127.0.0.1" "$@"; }
sql() { compose exec -T db psql -U accordai -d accordai -XAtc "$1"; }
counts() { sql "SELECT (SELECT count(*) FROM tenants), (SELECT count(*) FROM users), (SELECT count(*) FROM documents), (SELECT count(*) FROM standardised_records), (SELECT count(*) FROM audit_logs)"; }
stored_files() { compose exec -T api sh -c 'cd /app/storage && find . -type f -exec sha256sum {} + | sort -k2'; }
smoke() { compose --profile smoke run --rm --no-deps -T -e SMOKE_SITE="$site" smoke; }
switches() { compose exec -T api python -c 'from services.agents import dispatcher; from services import intake; print(dispatcher.enabled(), intake.enabled())'; }
wait_ready() {
  for _ in $(seq 60); do
    if web --fail --output /dev/null "https://$site/api/ready"; then return 0; fi
    sleep 2
  done
  fail "the site did not answer"
}
on_error() { local code=$?; if ((code)); then (cd "$server" && compose ps -a; compose logs --no-color --tail 60 migrate api proxy) || true; fi; exit "$code"; }
trap on_error EXIT

step "What already uses ports 80 and 443"
sudo ss -ltnp '( sport = :80 or sport = :443 )'

step "A server with its own clone, and an origin with one newer commit"
git clone --quiet --bare "$source_repo" "$STACK_TEST_DIR/origin.git"
git -C "$STACK_TEST_DIR/origin.git" update-ref refs/heads/features "$(git -C "$source_repo" rev-parse HEAD)"
git clone --quiet --branch features "$STACK_TEST_DIR/origin.git" "$server"
git clone --quiet --branch features "$STACK_TEST_DIR/origin.git" "$STACK_TEST_DIR/developer"
echo "newer version" > "$STACK_TEST_DIR/developer/STACK_TEST_MARKER"
git -C "$STACK_TEST_DIR/developer" add STACK_TEST_MARKER
git -C "$STACK_TEST_DIR/developer" -c user.name=test -c user.email=test@example.test commit --quiet -m "A newer version"
sed 's/admin off/admin off\n\tlocal_certs/' "$source_repo/deploy/Caddyfile" > "$STACK_TEST_DIR/Caddyfile"
cat > "$settings" <<ENV
ACCORDAI_DB_PASSWORD='$(secret)'
ACCORDAI_AUTH_SECRET='$(secret)'
ACCORDAI_TOTP_KEY='$(secret)'
ACCORDAI_API_CPUS=1
ACCORDAI_BIND=0.0.0.0
ACCORDAI_HTTP_PORT=80
ACCORDAI_HTTPS_PORT=443
ACCORDAI_SITE_ADDRESS=$site
ACCORDAI_RESTART=unless-stopped
ACCORDAI_FRONTEND_ORIGINS=https://app.example.test
ENV
cd "$server"

step "First start"
compose up -d --build --quiet-pull --wait --wait-timeout 300
wait_ready
for name in db api proxy; do
  same "$name keeps 3 log files of 10 MB" "json-file 10m 3" "$(docker inspect "$(compose ps -q "$name")" --format '{{.HostConfig.LogConfig.Type}} {{index .HostConfig.LogConfig.Config "max-size"}} {{index .HostConfig.LogConfig.Config "max-file"}}')"
done

step "The public address"
web --include "https://$site/api/health" | grep -i '^strict-transport-security: max-age=31536000' || fail "no HSTS"
same "http is sent to https" 308 "$(web --output /dev/null --write-out '%{http_code}' "http://$site/api/health")"
for origin in http://localhost:3000 http://192.168.1.10:3000; do
  same "no CORS for $origin" 0 "$(web --include -H "Origin: $origin" "https://$site/api/health" | grep -ic '^access-control-allow-origin' || true)"
  same "a request from $origin is refused" 403 "$(web --output /dev/null --write-out '%{http_code}' -X POST -H "Origin: $origin" -H 'X-Requested-With: AccountingIntelligence' "https://$site/api/auth/refresh")"
done
same "CORS for the website" 1 "$(web --include -H 'Origin: https://app.example.test' "https://$site/api/health" | grep -ic '^access-control-allow-origin: https://app.example.test' || true)"
if timeout 90 docker compose --env-file "$settings" -f deploy/compose.yaml run --rm --no-deps -T -e FRONTEND_ORIGINS=http://localhost:3000 api > "$STACK_TEST_DIR/refused.txt" 2>&1; then fail "a weak public start was accepted"; fi
grep -o 'Refusing to start on a public address: .*' "$STACK_TEST_DIR/refused.txt" | head -1 || fail "the refusal has no reason"

step "Agents and email intake: off, on by settings alone, off again"
same "off by default" "False False" "$(switches)"
cp "$settings" "$STACK_TEST_DIR/off.env"
printf 'ACCORDAI_AGENTS=on\nACCORDAI_MAIL_INTAKE=on\n' >> "$settings"
compose up -d --no-build --wait --wait-timeout 300
same "on by settings" "True True" "$(switches)"
cp "$STACK_TEST_DIR/off.env" "$settings"
compose up -d --no-build --wait --wait-timeout 300
same "off again" "False False" "$(switches)"

step "Data, then an update"
smoke
before="$(counts)"
files_before="$(stored_files)"
echo "tenants|users|documents|records|audit rows: $before"
[[ "$(cut -d'|' -f3 <<<"$before")" -ge 2 ]] || fail "the smoke test left no documents"
first="$(git rev-parse HEAD)"
bash deploy/release.sh update "$settings" | tee "$STACK_TEST_DIR/same.txt"
grep -q 'Already on' "$STACK_TEST_DIR/same.txt" || fail "an update with nothing new did something"
git -C "$STACK_TEST_DIR/developer" push --quiet origin features
image_before="$(docker image inspect accordai-api:staging --format '{{.Id}}')"
compose stop db
if bash deploy/release.sh update "$settings" > "$STACK_TEST_DIR/no-dump.txt" 2>&1; then fail "it updated without a database dump"; fi
grep 'could not be saved, so the update stopped' "$STACK_TEST_DIR/no-dump.txt" || fail "a failed dump gives no reason"
same "the commit after a failed dump" "$first" "$(git rev-parse HEAD)"
same "the image after a failed dump" "$image_before" "$(docker image inspect accordai-api:staging --format '{{.Id}}')"
same "dumps left by a failed dump" 0 "$(find "$settings.d" -name '*.dump' | wc -l)"
compose start db
wait_ready
began=$SECONDS
bash deploy/release.sh update "$settings"
echo "Update: $((SECONDS - began)) s"
wait_ready
compose exec -T api test -f STACK_TEST_MARKER || fail "the new version is not running"
same "rows after the update" "$before" "$(counts)"
same "files after the update" "$files_before" "$(stored_files)"

step "New data, then a rollback"
smoke
after="$(counts)"
files_after="$(stored_files)"
[[ "$after" != "$before" ]] || fail "the second smoke test added nothing"
began=$SECONDS
bash deploy/release.sh rollback "$settings"
echo "Rollback: $((SECONDS - began)) s"
wait_ready
if compose exec -T api test -f STACK_TEST_MARKER; then fail "the new version is still running"; fi
same "the old commit" "$first" "$(git rev-parse HEAD)"
same "rows after the rollback" "$after" "$(counts)"
same "files after the rollback" "$files_after" "$(stored_files)"

step "Docker restarts, as after a reboot"
sudo systemctl restart docker
wait_ready
same "rows after the restart" "$after" "$(counts)"

step "The nightly copy: off, then on"
bash deploy/backup.sh "$settings" | tee "$STACK_TEST_DIR/backup-off.txt"
grep -q 'not set up' "$STACK_TEST_DIR/backup-off.txt" || fail "the copy is not off by default"
GNUPGHOME="$STACK_TEST_DIR/gnupg"
export GNUPGHOME
mkdir -m 700 "$GNUPGHOME"
gpg --batch --quiet --passphrase '' --quick-generate-key 'Stack test' default default never
cat >> "$settings" <<ENV
ACCORDAI_BACKUP_GPG_KEY_BASE64=$(gpg --armor --export 'Stack test' | base64 -w0)
ACCORDAI_BACKUP_S3_URI=s3://staging-copies/nightly
ACCORDAI_BACKUP_S3_ENDPOINT=http://s3mock:9090
ACCORDAI_BACKUP_S3_REGION=us-east-1
ACCORDAI_BACKUP_S3_ACCESS_KEY_ID=test
ACCORDAI_BACKUP_S3_SECRET_ACCESS_KEY=test
ENV
compose --profile s3mock up -d --quiet-pull s3mock
for _ in $(seq 60); do
  if curl --silent --fail --output /dev/null -X PUT http://127.0.0.1:19090/staging-copies; then break; fi
  sleep 1
done
began=$SECONDS
bash deploy/backup.sh "$settings"
echo "Copy: $((SECONDS - began)) s"
curl --silent --fail "http://127.0.0.1:19090/staging-copies?list-type=2" | grep -o '<Key>[^<]*' | sed 's/<Key>//' | tee "$STACK_TEST_DIR/keys.txt"
same "four files in the bucket" 4 "$(wc -l < "$STACK_TEST_DIR/keys.txt")"
mkdir "$STACK_TEST_DIR/copy"
while read -r key; do
  curl --silent --fail --output "$STACK_TEST_DIR/copy/$(basename "$key")" "http://127.0.0.1:19090/staging-copies/$key"
done < "$STACK_TEST_DIR/keys.txt"
files_copy="$(find "$STACK_TEST_DIR/copy" -name '*.files.tar.gpg')"
database_copy="${files_copy%.files.tar.gpg}.tar.gpg"

step "OPS-03's restore drill, into an empty database"
docker run --rm -d --name stack-test-drill -p 127.0.0.1:5434:5432 -e POSTGRES_HOST_AUTH_METHOD=trust \
  "$(sed -n 's/^    image: \(postgres:.*\)/\1/p' deploy/compose.yaml)" >/dev/null
for _ in $(seq 30); do if docker exec stack-test-drill pg_isready -q -h 127.0.0.1 -U postgres; then break; fi; sleep 1; done
RESTORE_ADMIN_URL=postgresql://postgres@127.0.0.1:5434/postgres PG_BIN="${PG_BIN:-/usr/lib/postgresql/16/bin}" \
  bash scripts/ops/restore_drill.sh "$database_copy"
docker stop stack-test-drill >/dev/null

step "The guide's restore: everything removed, then put back from the copy"
compose --profile smoke --profile tools --profile backup --profile s3mock down --volumes
(cd "$STACK_TEST_DIR/copy" && sha256sum -c --quiet ./*.sha256)
gpg --quiet --decrypt "$database_copy" | tar -xOf - db.dump > "$STACK_TEST_DIR/db.dump"
gpg --quiet --decrypt "$files_copy" > "$STACK_TEST_DIR/files.tar"
compose up -d --wait db
compose exec -T db pg_restore -U accordai -d accordai --no-owner --exit-on-error < "$STACK_TEST_DIR/db.dump"
same "rows in the restored database" "$after" "$(counts)"
compose up -d --no-build --wait --wait-timeout 300
compose exec -T api tar -C /app/storage -xf - < "$STACK_TEST_DIR/files.tar"
wait_ready
same "rows after the start" "$after" "$(counts)"
same "files after the restore" "$files_after" "$(stored_files)"

step "Host set-up"
cp "$STACK_TEST_DIR/off.env" "$STACK_TEST_DIR/host.env"
[[ ! -e ~/.ssh/authorized_keys ]] || mv ~/.ssh/authorized_keys "$STACK_TEST_DIR/authorized_keys.before"
if sudo bash deploy/host-setup.sh "$STACK_TEST_DIR/host.env"; then fail "it ran without an SSH key"; fi
[[ ! -e /etc/ssh/sshd_config.d/10-accordai.conf ]] || fail "it changed SSH without a key"
mkdir -p ~/.ssh
chmod 700 ~/.ssh
ssh-keygen -q -t ed25519 -N '' -f "$STACK_TEST_DIR/key"
cp "$STACK_TEST_DIR/key.pub" ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
# A firewall like Oracle's: only SSH, then refuse. Added rule by rule, because iptables-restore would drop Docker's.
for file in /etc/iptables/rules.v4 /etc/docker/daemon.json; do [[ ! -e "$file" ]] || sudo mv "$file" "$STACK_TEST_DIR/"; done
sudo mkdir -p /etc/iptables
oracle_rules=("-m state --state RELATED,ESTABLISHED -j ACCEPT" "-p icmp -j ACCEPT" "-i lo -j ACCEPT"
  "-p tcp -m state --state NEW -m tcp --dport 22 -j ACCEPT" "-j REJECT --reject-with icmp-host-prohibited")
{
  printf '*filter\n:INPUT ACCEPT [0:0]\n:FORWARD ACCEPT [0:0]\n:OUTPUT ACCEPT [0:0]\n'
  printf -- '-A INPUT %s\n' "${oracle_rules[@]}"
  printf -- '-A FORWARD -j REJECT --reject-with icmp-host-prohibited\nCOMMIT\n'
} | sudo tee /etc/iptables/rules.v4 >/dev/null
for text in "${oracle_rules[@]}"; do read -ra rule <<<"$text"; sudo iptables -A INPUT "${rule[@]}"; done
sudo iptables -A FORWARD -j REJECT --reject-with icmp-host-prohibited
# Another "computer": a network of its own, whose requests arrive from outside. 80 and 443 go to Docker. A plain
# program on port 80 of a second address shows the machine's own rule.
sudo ip netns add visitor
sudo ip link add to-visitor type veth peer name eth0 netns visitor
sudo ip addr add 10.99.0.1/24 dev to-visitor
sudo ip link set to-visitor up
sudo ip netns exec visitor ip addr add 10.99.0.2/24 dev eth0
sudo ip netns exec visitor ip link set eth0 up
visit() { sudo ip netns exec visitor curl --silent --insecure --max-time 10 --output /dev/null --write-out '%{http_code}' "$@" || true; }
compose stop proxy
sudo python3 -m http.server 80 --bind 10.99.0.1 --directory "$STACK_TEST_DIR/developer/docs" >/dev/null 2>&1 &
sleep 2
same "port 80 before the set-up" 000 "$(visit http://10.99.0.1/)"
sudo bash deploy/host-setup.sh "$STACK_TEST_DIR/host.env"
same "port 80 after the set-up" 200 "$(visit http://10.99.0.1/)"
firewall() { sudo iptables -S INPUT; cat /etc/iptables/rules.v4; }
firewall_before="$(firewall)"
sudo bash deploy/host-setup.sh "$STACK_TEST_DIR/host.env" >/dev/null   # a second run changes nothing and still works
same "firewall after a second run" "$firewall_before" "$(firewall)"
for port in 22 80 443; do
  expected="-A INPUT -p tcp -m state --state NEW -m tcp --dport $port -j ACCEPT"
  same "one rule for port $port, now and after a restart" "1 1" "$(sudo iptables -S INPUT | grep -cxF -- "$expected") $(grep -cxF -- "$expected" /etc/iptables/rules.v4)"
done
sudo pkill -f '[h]ttp.server 80 --bind 10.99.0.1'
compose up -d --no-build --wait --wait-timeout 300
wait_ready
same "the site from another computer" 200 "$(visit --resolve "$site:443:10.99.0.1" "https://$site/api/ready")"
same "the build cache limit" 1 "$(grep -c defaultKeepStorage /etc/docker/daemon.json)"
same "no password over SSH" "passwordauthentication no" "$(sudo sshd -T | grep '^passwordauthentication')"
same "automatic updates" '"1"' "$(apt-config dump APT::Periodic::Unattended-Upgrade | cut -d' ' -f2 | tr -d ';')"
systemctl list-timers --no-pager accordai-backup.timer
sudo systemctl start accordai-backup.service
sudo journalctl --no-pager -u accordai-backup.service | grep 'not set up' || fail "the timer's service did not run"
wait_ready

step "Clean up"
compose --profile smoke --profile tools --profile backup --profile s3mock down --volumes
echo "ALL CHECKS PASSED on $(uname -m) in $SECONDS s"
