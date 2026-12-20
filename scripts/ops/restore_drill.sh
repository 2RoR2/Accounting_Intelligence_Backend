#!/usr/bin/env bash
# OPS-03: the restore drill (docs/RUNBOOK.md, section 5).
#
#   scripts/ops/restore_drill.sh <accordai-<time>.tar.gpg>
#
# Restores one backup made by backup_db.sh into a new, empty database on a PostgreSQL on this machine, compares
# every table's row count with the backup's manifest, and runs the migration check. Prints one result line and
# exits 0 on PASS, 1 on FAIL.
#
# Settings:
#   RESTORE_ADMIN_URL  postgresql:// URL of a PostgreSQL on this machine (127.0.0.1, localhost or ::1) whose role
#                      may create databases. The drill makes restore_drill_<time> there and drops it at the end.
#                      Any other host is refused: a drill never writes to a hosted database. The server's major
#                      version must be at least the backup's pg_dump and this pg_restore, or the drill fails at
#                      "version" before it creates anything.
#   GNUPGHOME          (optional) the keyring that holds the backup private key; gpg asks for its passphrase.
#   PYTHON             (optional) a Python with psycopg; default: the repository's .venv, then python3, then python.
#   PG_BIN             (optional) the folder of psql and pg_restore: the dump's pg_dump major or newer, and not
#                      newer than the server.
#   KEEP_RESTORED=1    (optional) keep the drill database to look around in it.
#   DRILL_LOG          (optional) a file the result line is appended to.
set -euo pipefail
umask 077

FORMAT="accordai-backup-1"
MAIN_TABLES="tenants users documents standardised_records line_items audit_logs agent_actions"
# The same query as backup_db.sh: one line per table in public, "<table> <rows>".
COUNT_SQL="SELECT c.relname || ' ' || (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM public.%I', c.relname), false, true, '')))[1]::text FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') ORDER BY c.relname;"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ -n "${PG_BIN:-}" ]]; then
  if command -v cygpath >/dev/null 2>&1; then PG_BIN="$(cygpath -u "$PG_BIN")"; fi
  PATH="$PG_BIN:$PATH"
fi

FILE="${1:-}"
START="$(date +%s)"
STAGE="start"
WORK=""
DB=""
CREATED=0
TABLES="-"
ROWS="-"
APPLIED="-"

finish() {
  local code=$? seconds result line
  trap - EXIT
  if ((CREATED)) && [[ "${KEEP_RESTORED:-}" != "1" ]]; then
    psql "$RESTORE_ADMIN_URL" -X -q -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$DB\" WITH (FORCE)" >/dev/null \
      || echo "restore_drill: could not drop $DB; drop it by hand" >&2
  elif ((CREATED)); then
    echo "Kept the drill database $DB (KEEP_RESTORED=1). Drop it when done."
  fi
  if [[ -n "$WORK" ]]; then rm -rf "$WORK"; fi
  seconds=$(($(date +%s) - START))
  result="PASS"
  ((code == 0)) || result="FAIL at $STAGE"
  line="drill $(date -u +%Y-%m-%dT%H:%M:%SZ) file=$(basename "${FILE:-none}") duration=${seconds}s tables=$TABLES rows=$ROWS migrations_applied=$APPLIED result=$result"
  echo "$line"
  if [[ -n "${DRILL_LOG:-}" ]]; then echo "$line" >> "$DRILL_LOG"; fi
  ((code == 0)) || exit 1
  exit 0
}
trap finish EXIT

fail() {
  echo "restore_drill: $*" >&2
  exit 1
}

[[ -n "$FILE" ]] || fail "usage: restore_drill.sh <backup.tar.gpg>"
[[ -f "$FILE" ]] || fail "no such file: $FILE"
[[ -n "${RESTORE_ADMIN_URL:-}" ]] || fail "RESTORE_ADMIN_URL is not set"
for tool in psql pg_restore gpg tar sha256sum; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool is not on PATH"
done
if [[ -z "${PYTHON:-}" ]]; then
  for candidate in "$ROOT/.venv/Scripts/python.exe" "$ROOT/.venv/bin/python" python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then PYTHON="$candidate"; break; fi
  done
fi
[[ -n "${PYTHON:-}" ]] || fail "no Python found; set PYTHON"

STAGE="target"
DB="restore_drill_$(date -u +%Y%m%d%H%M%S)_$RANDOM"
# The drill database's URL, refused unless the server is this machine. A host given as a query parameter
# (host=, hostaddr=, service=) would override the URL's host, so those are refused too.
TARGET="$("$PYTHON" -I -c '
import sys
from urllib.parse import parse_qs, urlsplit
url = urlsplit(sys.argv[1])
if url.scheme not in ("postgres", "postgresql"):
    sys.exit("RESTORE_ADMIN_URL must be a postgresql:// URL")
if (url.hostname or "") not in ("127.0.0.1", "localhost", "::1"):
    sys.exit("RESTORE_ADMIN_URL must point at this machine (127.0.0.1, localhost or ::1)")
if {"host", "hostaddr", "service"} & set(parse_qs(url.query)):
    sys.exit("RESTORE_ADMIN_URL must not name a host in its parameters")
print(url._replace(path="/" + sys.argv[2]).geturl())
' "$RESTORE_ADMIN_URL" "$DB")" || fail "refused RESTORE_ADMIN_URL"

STAGE="checksum"
if [[ -f "$FILE.sha256" ]]; then
  (cd "$(dirname "$FILE")" && sha256sum -c --quiet "$(basename "$FILE").sha256") || fail "the file does not match its .sha256"
  echo "Checksum file matches."
else
  echo "No .sha256 next to the backup; decryption still checks the file's integrity."
fi

STAGE="decrypt"
WORK="$(mktemp -d)"
# gpg checks the encrypted file's integrity (MDC or AEAD) and fails on a damaged or altered file.
gpg --quiet -o "$WORK/backup.tar" --decrypt "$FILE" || fail "could not decrypt (wrong key, or the file is damaged)"

STAGE="unpack"
tar -C "$WORK" -xf "$WORK/backup.tar" manifest.txt db.dump || fail "the backup does not hold manifest.txt and db.dump"
rm -f "$WORK/backup.tar"
tr -d '\r' < "$WORK/manifest.txt" > "$WORK/manifest.clean"

STAGE="manifest"
[[ "$(awk '$1 == "format" {print $2}' "$WORK/manifest.clean")" == "$FORMAT" ]] || fail "unknown backup format"
expected_sha="$(awk '$1 == "dump_sha256" {print $2}' "$WORK/manifest.clean")"
actual_sha="$(sha256sum "$WORK/db.dump" | cut -d' ' -f1)"
[[ -n "$expected_sha" && "$expected_sha" == "$actual_sha" ]] || fail "db.dump does not match the manifest's SHA-256"
dump_version="$(awk '$1 == "pg_dump_version" {$1 = ""; print substr($0, 2)}' "$WORK/manifest.clean")"
echo "Backup made $(awk '$1 == "created_utc" {print $2}' "$WORK/manifest.clean") by $dump_version."

STAGE="version"
# A dump can hold what only its pg_dump's server understands, and pg_restore writes the settings of its own version
# (pg_restore 17 sets transaction_timeout, which PostgreSQL 16 rejects). So neither may be newer than the server the
# drill restores into. Nothing is guessed: an unreadable version is a failure too.
first_number() { sed -E -n 's/^[^0-9]*([0-9]+).*/\1/p' <<<"$1" | head -n 1; }
dump_major="$(first_number "$dump_version")"
client_major="$(first_number "$(pg_restore --version | tr -d '\r')")"
server_num="$(psql "$RESTORE_ADMIN_URL" -X -q -A -t -v ON_ERROR_STOP=1 -c "SHOW server_version_num" | tr -d '\r ')" \
  || fail "could not read the server's version"
[[ "$server_num" =~ ^[0-9]{5,6}$ ]] || fail "could not read the server's version (got '$server_num')"
[[ -n "$dump_major" && -n "$client_major" ]] || fail "could not read the pg_dump or pg_restore version"
server_major=$((server_num / 10000))
if ((dump_major > server_major || client_major > server_major)); then
  fail "the backup's pg_dump is $dump_major and pg_restore is $client_major, but the server is PostgreSQL $server_major; restore into a server at least as new as both (docs/RUNBOOK.md, section 5)"
fi
echo "Versions: pg_dump $dump_major, pg_restore $client_major, server $server_major."

STAGE="create"
psql "$RESTORE_ADMIN_URL" -X -q -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"$DB\"" >/dev/null || fail "could not create $DB"
CREATED=1

STAGE="restore"
pg_restore --exit-on-error --no-owner --no-privileges -d "$TARGET" "$WORK/db.dump" || fail "pg_restore failed"

STAGE="counts"
grep '^table ' "$WORK/manifest.clean" | sort > "$WORK/expected.txt" || true
psql "$TARGET" -X -q -A -t -v ON_ERROR_STOP=1 -c "$COUNT_SQL" | tr -d '\r' | sed '/^$/d; s/^/table /' | sort > "$WORK/restored.txt"
TABLES="$(wc -l < "$WORK/expected.txt" | tr -d ' ')"
ROWS="$(awk '{s += $3} END {print s + 0}' "$WORK/expected.txt")"
[[ "$TABLES" -gt 0 ]] || fail "the manifest lists no tables"
for table in $MAIN_TABLES; do
  want="$(awk -v t="$table" '$2 == t {print $3}' "$WORK/expected.txt")"
  [[ -z "$want" ]] || echo "  $table: $want rows in the backup, $(awk -v t="$table" '$2 == t {print $3}' "$WORK/restored.txt") restored"
done
if ! diff "$WORK/expected.txt" "$WORK/restored.txt" > "$WORK/counts.diff"; then
  echo "Row counts differ (< backup, > restored):" >&2
  cat "$WORK/counts.diff" >&2
  fail "row counts differ"
fi
echo "Row counts match for all $TABLES tables ($ROWS rows)."

STAGE="migrations"
# The migration check: apply any migration the backup is missing, then check the schema the API needs.
"$PYTHON" -I - "$ROOT" "$TARGET" > "$WORK/migrations.txt" <<'PY' || fail "the migration check failed"
import sys
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root))
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from database.schema_compatibility import apply_migrations  # noqa: E402

with psycopg.connect(sys.argv[2], row_factory=dict_row) as db:
    applied = apply_migrations(db, root / "database/PostgreSQL Database schema.sql", root / "database/migrations")
print(len(applied))
for name in applied:
    print("applied", name)
PY
APPLIED="$(head -n 1 "$WORK/migrations.txt" | tr -d '\r')"
sed -n '2,$p' "$WORK/migrations.txt"
echo "Migration check passed; $APPLIED migration(s) applied on top of the backup."
STAGE="done"
