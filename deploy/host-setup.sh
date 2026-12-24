#!/usr/bin/env bash
# Prepare an Ubuntu 24.04 server for the staging stack (OPS-05, docs/DEPLOY_STAGING.md, section 9). Safe to run again.
#
#   sudo bash deploy/host-setup.sh [settings file]
#
# - Docker with Compose, started at boot
# - automatic security updates, with a restart at 04:30 Malaysian time when one needs it
# - SSH by key only, and no root sign-in. Refused when the calling user has no key, which would lock everyone out
# - a limit on the system log
# - with a settings file: the nightly backup timer (03:00 Malaysian time). It does nothing until the backup is set up
#
# - a limit on Docker's build cache
# - ports 80 and 443 opened in the machine's own firewall, when it has rules that refuse them. Oracle's Ubuntu images
#   accept only SSH (sources in docs/DEPLOY_STAGING.md, section 9). It only adds two rules that accept, so it cannot
#   close SSH, and it uses neither UFW, which Oracle warns against, nor iptables-restore, which drops Docker's rules
#
# Oracle's network rules must be opened as well, in its console. The script ends by listing what listens.
set -euo pipefail

((EUID == 0)) || { echo "Run it with sudo." >&2; exit 1; }
# shellcheck source=/dev/null
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]] || { echo "This script is for Ubuntu 24.04, not $PRETTY_NAME." >&2; exit 1; }
user="${SUDO_USER:-}"
[[ -n "$user" && "$user" != root ]] || { echo "Run it with sudo from your own user, not as root." >&2; exit 1; }
home="$(getent passwd "$user" | cut -d: -f6)"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
settings=""
if [[ -n "${1:-}" ]]; then
  [[ -f "$1" ]] || { echo "No such settings file: $1" >&2; exit 1; }
  settings="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
  # systemd splits a line at spaces and reads % itself.
  [[ "$settings$repo" =~ ^[A-Za-z0-9/._-]+$ ]] || { echo "Use folder names without spaces or special characters." >&2; exit 1; }
fi
grep -qsE '^[^#]*(ssh-|ecdsa-|sk-)' "$home/.ssh/authorized_keys" \
  || { echo "$user has no SSH key in $home/.ssh/authorized_keys. Nothing was changed." >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq unattended-upgrades git curl
if ! docker compose version >/dev/null 2>&1; then apt-get install -y -qq docker.io docker-compose-v2 docker-buildx; fi
# Docker's own limit for its build cache; older layers go first. Updates leave no other old images (release.sh).
if [[ ! -e /etc/docker/daemon.json ]]; then
  mkdir -p /etc/docker
  echo '{"builder": {"gc": {"enabled": true, "defaultKeepStorage": "5GB"}}}' > /etc/docker/daemon.json
  if ! dockerd --validate --config-file /etc/docker/daemon.json; then
    rm /etc/docker/daemon.json
    echo "Docker did not accept the build cache limit, so it has been removed." >&2
    exit 1
  fi
  systemctl restart docker
elif ! grep -q defaultKeepStorage /etc/docker/daemon.json; then
  echo "NOTE: /etc/docker/daemon.json exists and was left alone, so the build cache has Docker's own limit."
fi
systemctl enable --now docker
usermod -aG docker "$user"
major="$(docker version --format '{{.Server.Version}}' | cut -d. -f1)"
((major >= 25)) || { echo "Docker $major is too old: the stack needs 25 or newer." >&2; exit 1; }

cat > /etc/apt/apt.conf.d/52accordai <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
CONF
timedatectl set-timezone Asia/Kuala_Lumpur

# The first value wins in sshd, so this file sorts before cloud-init's.
cat > /etc/ssh/sshd_config.d/10-accordai.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
CONF
mkdir -p /run/sshd
if ! sshd -t; then
  rm /etc/ssh/sshd_config.d/10-accordai.conf
  echo "The SSH settings were not accepted and have been removed." >&2
  exit 1
fi
systemctl try-reload-or-restart ssh
effective="$(sshd -T)"
for line in "passwordauthentication no" "kbdinteractiveauthentication no" "permitrootlogin no"; do
  grep -qx "$line" <<<"$effective" || { echo "SSH does not have: $line" >&2; exit 1; }
done

web_rule() { echo "INPUT -p tcp -m state --state NEW -m tcp --dport $1 -j ACCEPT"; }
closed='^-A INPUT .*-j (REJECT|DROP)|^-P INPUT DROP|^:INPUT DROP'
# Now: first in the list, so before any rule that refuses.
if iptables -S INPUT | grep -qE "$closed"; then
  for port in 443 80; do
    read -ra rule <<<"$(web_rule "$port")"
    iptables -C "${rule[@]}" 2>/dev/null || iptables -I "${rule[@]}"
    echo "Firewall: port $port is open."
  done
fi
# After a restart: the file that Oracle's image loads. The new lines go before the first INPUT rule.
saved=/etc/iptables/rules.v4
if [[ -f "$saved" ]] && grep -qE "$closed" "$saved"; then
  new="$(mktemp)"
  cp "$saved" "$new"
  for port in 443 80; do
    line="-A $(web_rule "$port")"
    grep -qxF -- "$line" "$new" || sed -i "0,/^-A INPUT /s//$line\n&/" "$new"
    grep -qxF -- "$line" "$new" || { echo "Port $port could not be added to $saved. The file was not changed." >&2; exit 1; }
  done
  iptables-restore --test < "$new" || { echo "The new $saved is not valid. The file was not changed." >&2; exit 1; }
  if ! cmp -s "$new" "$saved"; then
    [[ -e "$saved.before-accordai" ]] || cp -p "$saved" "$saved.before-accordai"
    cat "$new" > "$saved"
  fi
  rm "$new"
fi

mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nSystemMaxUse=200M\n' > /etc/systemd/journald.conf.d/accordai.conf
systemctl restart systemd-journald

if [[ -n "$settings" ]]; then
  chown "$user" "$settings"
  chmod 600 "$settings"
  cat > /etc/systemd/system/accordai-backup.service <<UNIT
[Unit]
Description=AccordAI staging: nightly encrypted copy
Requires=docker.service
After=docker.service network-online.target

[Service]
Type=oneshot
User=$user
ExecStart=/usr/bin/bash $repo/deploy/backup.sh $settings
UNIT
  cat > /etc/systemd/system/accordai-backup.timer <<'UNIT'
[Unit]
Description=AccordAI staging: nightly encrypted copy

[Timer]
OnCalendar=*-*-* 03:00:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  systemctl daemon-reload
  systemctl enable --now accordai-backup.timer
fi

echo
echo "Done: Docker $(docker version --format '{{.Server.Version}}'), SSH by key only, automatic security updates."
[[ -n "$settings" ]] && echo "Nightly copy: timer on. See it with: systemctl list-timers accordai-backup.timer"
echo "Sign out and in again before you use docker without sudo."
echo "Listening beyond this machine (expected: 22, and 80 and 443 while the stack runs):"
ss -Htln | awk '{print $4}' | grep -vE '^(127\.|\[::1\])' | sed 's/.*://' | sort -nu | sed 's/^/  port /' || true
