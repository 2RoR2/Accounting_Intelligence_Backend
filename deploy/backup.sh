#!/usr/bin/env bash
# One encrypted copy of the staging database and files, stored away from the server (OPS-05, docs/DEPLOY_STAGING.md,
# section 11). host-setup.sh runs it every night.
#
#   bash deploy/backup.sh ~/accordai-staging.env
#
# Off until every ACCORDAI_BACKUP_ setting is filled in: it then names what is missing and ends without an error.
#   backup-dump    reads the database and files, and encrypts. It has no way out to the internet.
#   backup-store   uploads the encrypted files. It has no database password and cannot see the documents.
set -euo pipefail

file="${1:-}"
[[ -f "$file" ]] || { echo "usage: backup.sh <settings file>" >&2; exit 1; }
settings="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
cd "$(dirname "${BASH_SOURCE[0]}")/.."
files=(-f deploy/compose.yaml)
if [[ -n "${ACCORDAI_COMPOSE_EXTRA:-}" ]]; then files+=(-f "$ACCORDAI_COMPOSE_EXTRA"); fi
compose() { docker compose --env-file "$settings" "${files[@]}" --profile backup "$@"; }

exec 9>"$settings.lock"
flock --wait 900 9 || { echo "An update is still running. No copy was made." >&2; exit 1; }

code=0
compose run --rm --no-deps -T backup-store preflight || code=$?
if ((code == 3)); then exit 0; fi   # not set up: preflight has said what is missing
if ((code)); then exit "$code"; fi
old="$(docker image inspect accordai-backup:staging --format '{{.Id}}' 2>/dev/null || true)"
compose build --quiet backup-dump
if [[ -n "$old" && "$old" != "$(docker image inspect accordai-backup:staging --format '{{.Id}}')" ]]; then
  docker image rm "$old" >/dev/null 2>&1 || true   # this script's own older image
fi
compose run --rm --no-deps -T backup-dump
compose run --rm --no-deps -T backup-store store
