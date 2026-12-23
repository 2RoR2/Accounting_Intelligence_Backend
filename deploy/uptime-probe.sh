#!/usr/bin/env bash
# Is the staging server up, seen from outside it? (OPS-01, docs/DEPLOY_STAGING.md, section 6)
# Used by .github/workflows/staging-uptime.yml. Run it from another machine: a check on the host stops with the host.
#
#   UPTIME_URL=https://staging.example.org bash deploy/uptime-probe.sh
#
# Asks GET /api/ready, which never wakes an idle database. Exit 0 = up; 1 = down after every try; 2 = wrong settings.
# The address is never printed, because the logs of a public repository are public.
set -u

url="${UPTIME_URL:-}"
tries="${UPTIME_TRIES:-3}"
pause="${UPTIME_PAUSE_SECONDS:-20}"

if [[ ! "$url" =~ ^https://[^/@[:space:]]+/?$ ]]; then
  echo "UPTIME_URL must be https:// and a host name, with no path or sign-in part."
  exit 2
fi
body="$(mktemp)"
trap 'rm -f "$body"' EXIT

for ((try = 1; try <= tries; try++)); do
  # shellcheck disable=SC2086  # UPTIME_CURL_OPTIONS is a list of options, for a rehearsal with a local certificate
  status="$(curl --silent --max-time 15 ${UPTIME_CURL_OPTIONS:-} --output "$body" --write-out '%{http_code}' "${url%/}/api/ready")"
  reason=$?
  if [[ "$status" == 200 ]] && grep -Eq '"status": ?"ready"' "$body"; then
    echo "up (try $try)"
    exit 0
  fi
  if [[ $reason -ne 0 ]]; then
    echo "try $try: no answer (curl exit code $reason)"
  else
    echo "try $try: HTTP $status"
  fi
  ((try < tries)) && sleep "$pause"
done
echo "DOWN after $tries tries"
exit 1
