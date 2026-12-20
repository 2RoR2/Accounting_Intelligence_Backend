#!/usr/bin/env bash
# OPS-03: dump the database, read the dump back, and encrypt it to the backup public key (docs/RUNBOOK.md).
#
#   scripts/ops/backup_db.sh preflight        name the settings that are missing (names only); always exits 0
#   scripts/ops/backup_db.sh dump <out-dir>   write accordai-<UTC time>.tar.gpg and its .sha256 into <out-dir>
#
# Settings, read from the environment and never printed:
#   BACKUP_DATABASE_URL    postgresql:// URL of the database to dump. A direct connection, not a pooler: the dump
#                          and the row counts share one exported snapshot. A role that can read every table.
#   BACKUP_GPG_PUBLIC_KEY  the ASCII-armoured OpenPGP public key the backup is encrypted to. Only the public key:
#                          the private key is never where this runs, so this machine cannot read a backup.
#   BACKUP_PREFLIGHT_ALSO  (optional) more setting names that preflight requires, separated by spaces.
#   PG_BIN                 (optional) the folder of psql, pg_dump and pg_restore.
#
# The encrypted file holds a tar of two files: db.dump (pg_dump custom format) and manifest.txt (the dump's
# SHA-256 and the row count of every table, counted in the dump's own snapshot). restore_drill.sh reads both.
set -euo pipefail
umask 077

FORMAT="accordai-backup-1"
# One line per table in public: "<table> <rows>". restore_drill.sh runs the same query on the restored copy.
COUNT_SQL="SELECT c.relname || ' ' || (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM public.%I', c.relname), false, true, '')))[1]::text FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') ORDER BY c.relname;"

if [[ -n "${PG_BIN:-}" ]]; then
  if command -v cygpath >/dev/null 2>&1; then PG_BIN="$(cygpath -u "$PG_BIN")"; fi
  PATH="$PG_BIN:$PATH"
fi

WORK=""
PART=""
TO_PSQL=""
FROM_PSQL=""

die() {
  echo "backup_db: $*" >&2
  exit 2
}

cleanup() {
  if [[ -n "$TO_PSQL" ]]; then exec {TO_PSQL}>&- || true; fi
  if [[ -n "$FROM_PSQL" ]]; then exec {FROM_PSQL}<&- || true; fi
  if [[ -n "${PSQL_PID:-}" ]]; then kill "$PSQL_PID" 2>/dev/null || true; fi
  if [[ -n "$PART" && -e "$PART" ]]; then rm -f "$PART"; fi
  if [[ -n "$WORK" ]]; then rm -rf "$WORK"; fi
}

preflight() {
  local missing=() name text
  # shellcheck disable=SC2086  # the optional list is split on spaces on purpose
  for name in BACKUP_DATABASE_URL BACKUP_GPG_PUBLIC_KEY ${BACKUP_PREFLIGHT_ALSO:-}; do
    [[ -n "${!name:-}" ]] || missing+=("$name")
  done
  if ((${#missing[@]})); then
    text="Backups are not configured, so nothing was dumped. Missing: ${missing[*]}. See docs/RUNBOOK.md, section 2."
    echo "$text"
    if [[ "${GITHUB_ACTIONS:-}" == "true" ]]; then
      echo "::notice title=Backups not configured::$text"
      if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then printf '### Backup skipped\n\n%s\n' "$text" >> "$GITHUB_STEP_SUMMARY"; fi
    fi
    if [[ -n "${GITHUB_OUTPUT:-}" ]]; then echo "configured=false" >> "$GITHUB_OUTPUT"; fi
  else
    echo "Backups are configured."
    if [[ -n "${GITHUB_OUTPUT:-}" ]]; then echo "configured=true" >> "$GITHUB_OUTPUT"; fi
  fi
}

# Read one line from the psql session into the variable named $1, without the \r that psql on Windows adds.
read_line() {
  local _read
  IFS= read -r _read <&"$FROM_PSQL" || return 1
  printf -v "$1" '%s' "${_read%$'\r'}"
}

send() {
  printf '%s\n' "$1" >&"$TO_PSQL"
}

dump() {
  local out="${1:-}" tool keyinfo fingerprint capabilities server_version snapshot line ended=0
  [[ -n "$out" ]] || die "usage: backup_db.sh dump <out-dir>"
  [[ -n "${BACKUP_DATABASE_URL:-}" ]] || die "BACKUP_DATABASE_URL is not set"
  [[ -n "${BACKUP_GPG_PUBLIC_KEY:-}" ]] || die "BACKUP_GPG_PUBLIC_KEY is not set"
  for tool in psql pg_dump pg_restore gpg tar sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || die "$tool is not on PATH"
  done
  if [[ "${GITHUB_ACTIONS:-}" == "true" && "$BACKUP_DATABASE_URL" =~ @([^/:?]+) ]]; then
    echo "::add-mask::${BASH_REMATCH[1]}"  # the database host stays out of the job log, also in error messages
  fi
  mkdir -p "$out"
  WORK="$(mktemp -d)"
  trap cleanup EXIT

  # The key: a public key with an encryption key in it, and no private key.
  export GNUPGHOME="$WORK/gnupg"
  mkdir "$GNUPGHOME"  # 0700 from the umask
  printf '%s\n' "$BACKUP_GPG_PUBLIC_KEY" > "$WORK/key.asc"
  keyinfo="$(gpg --batch --no-tty --with-colons --show-keys "$WORK/key.asc" 2>/dev/null)" \
    || die "BACKUP_GPG_PUBLIC_KEY is not a readable OpenPGP key"
  if grep -q '^sec' <<<"$keyinfo"; then die "BACKUP_GPG_PUBLIC_KEY holds a private key. Store only the public key."; fi
  fingerprint="$(awk -F: '/^fpr/ {print $10; exit}' <<<"$keyinfo")"
  capabilities="$(awk -F: '/^pub/ {print $12; exit}' <<<"$keyinfo")"
  [[ -n "$fingerprint" ]] || die "BACKUP_GPG_PUBLIC_KEY holds no key"
  [[ "$capabilities" == *E* ]] || die "BACKUP_GPG_PUBLIC_KEY has no key that can encrypt"

  # One read-only transaction: its snapshot is exported to pg_dump, and the row counts are taken in it too.
  coproc PSQL { psql "$BACKUP_DATABASE_URL" -X -q -A -t -v ON_ERROR_STOP=1; }
  # The coprocess's own descriptors: closing TO_PSQL gives psql its end of input. (No copies: a copy left open
  # would keep psql waiting.) read_line and send run in this shell, never in a subshell, so the descriptors hold.
  TO_PSQL="${PSQL[1]}"
  FROM_PSQL="${PSQL[0]}"
  send "SET idle_in_transaction_session_timeout = 0;"
  send "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;"
  send "SELECT current_setting('server_version_num');"
  read_line server_version || die "could not open a session on the database"
  send "SELECT pg_export_snapshot();"
  read_line snapshot || die "could not export a snapshot (a pooled connection cannot: use the direct one)"

  pg_dump --format=custom --no-owner --no-privileges --snapshot="$snapshot" -f "$WORK/db.dump" "$BACKUP_DATABASE_URL" \
    || die "pg_dump failed"

  send "$COUNT_SQL"
  send "SELECT '--end--';"
  : > "$WORK/counts.txt"
  while read_line line; do
    if [[ "$line" == "--end--" ]]; then ended=1; break; fi
    echo "table $line" >> "$WORK/counts.txt"
  done
  ((ended)) || die "could not count the rows"
  send "COMMIT;"
  exec {TO_PSQL}>&- {FROM_PSQL}<&-
  TO_PSQL=""
  FROM_PSQL=""
  wait "$PSQL_PID" || die "the database session ended with an error"
  PSQL_PID=""

  # Read every block of the archive back: a truncated or corrupt dump stops here, before it is stored.
  pg_restore -f - "$WORK/db.dump" > /dev/null || die "the dump does not read back"

  local sha bytes stamp name tables rows
  sha="$(sha256sum "$WORK/db.dump" | cut -d' ' -f1)"
  bytes="$(wc -c < "$WORK/db.dump" | tr -d ' ')"
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  {
    echo "format $FORMAT"
    echo "created_utc $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "server_version_num $server_version"
    echo "pg_dump_version $(pg_dump --version | tr -d '\r')"
    echo "dump_sha256 $sha"
    echo "dump_bytes $bytes"
    echo "encrypted_to $fingerprint"
    cat "$WORK/counts.txt"
  } > "$WORK/manifest.txt"

  name="accordai-$stamp.tar.gpg"
  PART="$out/$name.part"
  tar -C "$WORK" -cf - manifest.txt db.dump \
    | gpg --batch --yes --quiet --no-tty --trust-model always --recipient-file "$WORK/key.asc" -o "$PART" --encrypt \
    || die "encryption failed"
  mv "$PART" "$out/$name"
  PART=""
  (cd "$out" && sha256sum "$name" > "$name.sha256")

  tables="$(wc -l < "$WORK/counts.txt" | tr -d ' ')"
  rows="$(awk '{s += $3} END {print s + 0}' "$WORK/counts.txt")"
  echo "Backup written: $name ($(wc -c < "$out/$name" | tr -d ' ') bytes encrypted; $tables tables, $rows rows; key $fingerprint)"
  if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    echo "name=$name" >> "$GITHUB_OUTPUT"
    echo "file=$out/$name" >> "$GITHUB_OUTPUT"
  fi
}

case "${1:-}" in
  preflight) preflight ;;
  dump) dump "${2:-}" ;;
  *) die "usage: backup_db.sh preflight | backup_db.sh dump <out-dir>" ;;
esac
