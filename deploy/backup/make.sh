#!/usr/bin/env bash
# Runs in the backup-dump container (OPS-05). Writes to /backups:
#   accordai-<UTC time>.tar.gpg         the database, made and read back by scripts/ops/backup_db.sh (OPS-03)
#   accordai-<UTC time>.files.tar.gpg   the uploaded files
#   and a .sha256 beside each
# The database goes first, so every file it names is in the copy unless someone deleted it in between.
set -euo pipefail
umask 077

rm -f /backups/accordai-*   # left by a night whose upload failed; tonight's copy replaces it
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
base64 -d <<<"$BACKUP_GPG_KEY_BASE64" > "$work/key.asc" || { echo "ACCORDAI_BACKUP_GPG_KEY_BASE64 is not base64" >&2; exit 2; }
BACKUP_GPG_PUBLIC_KEY="$(cat "$work/key.asc")"
export BACKUP_GPG_PUBLIC_KEY

bash /ops/backup_db.sh dump /backups
database="$(find /backups -name 'accordai-*.tar.gpg')"
files="${database%.tar.gpg}.files.tar.gpg"

export GNUPGHOME="$work/gnupg"
mkdir "$GNUPGHOME"
tar -C /documents -cf - . \
  | gpg --batch --yes --quiet --no-tty --trust-model always --recipient-file "$work/key.asc" -o "$files.part" --encrypt
mv "$files.part" "$files"
(cd /backups && sha256sum "$(basename "$files")" > "$files.sha256")
echo "Files written: $(basename "$files") ($(find /documents -type f | wc -l) files)"
