#!/usr/bin/env bash
# Builds the image, starts a throwaway stack, reads two synthetic scans, prints memory and time, removes the stack.
# The Linux counterpart of build-smoke.ps1 (OPS-01), for a server without PowerShell (OPS-05).
#
#   bash deploy/build-smoke.sh                                      no limits
#   API_MEMORY=512m API_CPUS=0.5 bash deploy/build-smoke.sh         the Render profile
#   SKIP_BUILD=1 API_CPUS=1 bash deploy/build-smoke.sh              with the image already built
#
# The stack has its own project name, port and random secrets, so it never touches the real staging stack.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project=accordai-smoke
compose() { docker compose -p "$project" -f "$here/compose.yaml" "$@"; }

free_memory=$(awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
free_disk=$(df -Pm "$here" | awk 'NR == 2 {print $4}')
echo "Machine: $(uname -m), $(nproc) CPUs; free: $free_memory MB memory, $free_disk MB disk"
if ((free_memory < 1500 || free_disk < 5000)); then
  echo "Not enough room (needs 1500 MB memory and 5000 MB disk). Nothing was started." >&2
  exit 1
fi

# Nothing from the shell or a settings file reaches the test.
for name in $(compgen -e | grep '^ACCORDAI_' || true); do unset "$name"; done
secret() { head -c 36 /dev/urandom | base64 | tr -d '\n'; }
port="${HTTPS_PORT:-18443}"
export ACCORDAI_IMAGE=accordai-api:smoke
export ACCORDAI_API_MEMORY="${API_MEMORY:-0}" ACCORDAI_API_CPUS="${API_CPUS:-0}"
export ACCORDAI_HTTP_PORT="${HTTP_PORT:-18080}" ACCORDAI_HTTPS_PORT="$port"
export ACCORDAI_FRONTEND_ORIGINS="https://localhost:$port"
ACCORDAI_DB_PASSWORD="$(secret)" ACCORDAI_AUTH_SECRET="$(secret)" ACCORDAI_TOTP_KEY="$(secret)"
export ACCORDAI_DB_PASSWORD ACCORDAI_AUTH_SECRET ACCORDAI_TOTP_KEY

finish() {
  local code=$?
  if ((code)); then compose logs --no-color --tail 60 migrate api proxy || true; fi
  compose --profile smoke --profile tools down --volumes >/dev/null 2>&1 || echo "Could not remove the project $project" >&2
  exit "$code"
}
trap finish EXIT

if [[ -z "${SKIP_BUILD:-}" ]]; then
  began=$SECONDS
  compose build --quiet api
  echo "Build: $((SECONDS - began)) s"
fi
echo "Image: $(docker image inspect "$ACCORDAI_IMAGE" --format '{{.Os}}/{{.Architecture}}, {{.Size}} bytes')"
began=$SECONDS
compose up -d --quiet-pull --wait --wait-timeout 300
echo "Start, with migrations: $((SECONDS - began)) s"
curl --insecure --silent --show-error --fail --output /dev/null "https://localhost:$port/api/ready"
compose run --rm --no-deps smoke
api="$(compose ps -q api)"
docker inspect "$api" --format 'API container: memory limit {{.HostConfig.Memory}} bytes, CPU {{.HostConfig.NanoCpus}} nano, OOM killed {{.State.OOMKilled}}, restarts {{.RestartCount}}'
docker exec "$api" sh -c 'echo "Kernel: peak=$(cat /sys/fs/cgroup/memory.peak) $(grep oom_kill /sys/fs/cgroup/memory.events | tr "\n" " ")"'
