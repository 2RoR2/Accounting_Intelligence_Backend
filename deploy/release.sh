#!/usr/bin/env bash
# Update the staging server, or go back to the version before (OPS-05, docs/DEPLOY_STAGING.md, section 10).
#
#   bash deploy/release.sh update   ~/accordai-staging.env [branch, tag or commit; default features]
#   bash deploy/release.sh rollback ~/accordai-staging.env
#
# update: saves a database dump on this server, builds the new version, applies its migrations and starts it.
# rollback: starts the previous image from the previous commit. No data is removed, so what people entered since the
# update stays. Migrations only add, and are not undone. A second rollback goes forward again.
#
# Two images are kept, accordai-api:staging and accordai-api:previous. Beside the settings file, the folder
# <settings file>.d holds the previous commit and the last three dumps. The dumps are not encrypted.
set -euo pipefail

IMAGE=accordai-api:staging
PREVIOUS=accordai-api:previous
BUILDING=accordai-api:before-update

die() { echo "release: $*" >&2; exit 1; }

compose() {
  local files=(-f deploy/compose.yaml)
  if [[ -n "${ACCORDAI_COMPOSE_EXTRA:-}" ]]; then files+=(-f "$ACCORDAI_COMPOSE_EXTRA"); fi
  ACCORDAI_IMAGE="$IMAGE" docker compose --env-file "$settings" "${files[@]}" "$@"
}

start() {
  compose up -d --no-build --wait --wait-timeout 300 \
    || die "the new containers are not healthy. See: docker compose --env-file $settings -f deploy/compose.yaml logs --tail 100 api migrate. To go back: bash deploy/release.sh rollback $settings"
  echo "Running $(git log -1 --format='%h %s')"
}

update() {
  local target now old dump
  git fetch --quiet --tags origin
  target="$(git rev-parse --verify --quiet "origin/$ref^{commit}" || git rev-parse --verify --quiet "$ref^{commit}")" \
    || die "no branch, tag or commit called $ref"
  now="$(git rev-parse HEAD)"
  if [[ "$target" == "$now" ]]; then echo "Already on $ref ($(git log -1 --format=%h)). Nothing was changed."; return; fi
  docker image inspect "$IMAGE" >/dev/null 2>&1 || die "$IMAGE does not exist. Start the stack once first (section 2)."
  (($(df -Pm . | awk 'NR == 2 {print $4}') > 5000)) || die "less than 5 GB of free disk space"

  mkdir -p "$state"
  chmod 700 "$state"
  dump="$state/before-$(date -u +%Y%m%dT%H%M%SZ).dump"
  compose exec -T db pg_dump -U accordai -d accordai -Fc > "$dump" || { rm -f "$dump"; die "the database could not be saved, so the update stopped. Nothing was changed."; }
  [[ -s "$dump" ]] || { rm -f "$dump"; die "the database dump is empty, so the update stopped. Nothing was changed."; }
  echo "Database saved: $dump ($(wc -c < "$dump") bytes)"
  # Here, not at the end, so that updates that fail again and again cannot fill the disk.
  find "$state" -maxdepth 1 -name 'before-*.dump' | sort -r | tail -n +4 | xargs -r rm -f

  docker tag "$IMAGE" "$BUILDING"
  git checkout --quiet --detach "$target"
  if ! compose build --quiet api; then
    git checkout --quiet --detach "$now"
    docker tag "$BUILDING" "$IMAGE"
    docker image rm "$BUILDING" >/dev/null
    die "the build failed. The old version is still running, and nothing was changed."
  fi
  old="$(docker image inspect "$PREVIOUS" --format '{{.Id}}' 2>/dev/null || true)"
  docker tag "$BUILDING" "$PREVIOUS"
  docker image rm "$BUILDING" >/dev/null
  echo "$now" > "$state/previous-commit"
  start
  # Older than the previous version: not needed again. Refused, and kept, while anything still uses it.
  if [[ -n "$old" ]]; then docker image rm "$old" >/dev/null 2>&1 || true; fi
}

rollback() {
  local target now
  [[ -s "$state/previous-commit" ]] || die "no earlier version is recorded in $state"
  target="$(cat "$state/previous-commit")"
  docker image inspect "$PREVIOUS" >/dev/null 2>&1 || die "$PREVIOUS does not exist"
  now="$(git rev-parse HEAD)"
  git checkout --quiet --detach "$target"
  docker tag "$IMAGE" "$BUILDING"
  docker tag "$PREVIOUS" "$IMAGE"
  docker tag "$BUILDING" "$PREVIOUS"
  docker image rm "$BUILDING" >/dev/null
  echo "$now" > "$state/previous-commit"
  start
}

# Everything runs from main, which bash has read completely before git replaces this file.
main() {
  local action="${1:-}" file="${2:-}"
  ref="${3:-features}"
  [[ "$action" == update || "$action" == rollback ]] && [[ -f "$file" ]] \
    || die "usage: release.sh update|rollback <settings file> [branch, tag or commit]"
  settings="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
  state="$settings.d"
  cd "$(dirname "${BASH_SOURCE[0]}")/.."
  [[ -z "$(git status --porcelain --untracked-files=no)" ]] || die "files in this folder were changed by hand. Undo that first (git status)."
  exec 9>"$settings.lock"
  flock --nonblock 9 || die "another update, rollback or backup is running"
  "$action"
}
main "$@"
exit
