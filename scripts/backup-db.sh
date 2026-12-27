#!/usr/bin/env bash
# Back up the PostgreSQL database to a file, and prove the file can be restored.
#
#   scripts/backup-db.sh
#
# BACKUP_DIR    where to write (default ~/backups/travel-ai)
# BACKUP_KEEP   how many of the newest backups to keep (default 30)
# DB_CONTAINER  database container (default: the db service of this project)
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077 # backups hold email addresses and chats

dir="${BACKUP_DIR:-$HOME/backups/travel-ai}"
keep="${BACKUP_KEEP:-30}"
[[ "$keep" =~ ^[1-9][0-9]*$ ]] || { echo "BACKUP_KEEP must be a positive number" >&2; exit 2; }
db="${DB_CONTAINER:-$(docker compose ps -q db)}"
[ -n "$db" ] || { echo "The database container is not running" >&2; exit 1; }

mkdir -p "$dir"
tmp=$(mktemp "$dir/.partial-XXXXXX")
check=travelai_backup_check

# $POSTGRES_USER and $POSTGRES_DB are set inside the container
in_db() { docker exec -i -e PGOPTIONS="-c client_min_messages=warning" "$db" sh -c "$1"; }

cleanup() {
  status=$?
  rm -f "$tmp"
  in_db "dropdb -U \"\$POSTGRES_USER\" --if-exists $check" >/dev/null 2>&1 || true
  # Started by the systemd timer: nobody reads the output, so show a desktop message
  if [ "$status" -ne 0 ] && [ -n "${INVOCATION_ID:-}" ]; then
    notify-send -u critical "Travel-AI backup failed" \
      "journalctl --user -u travelai-backup" 2>/dev/null || true
  fi
}
trap cleanup EXIT

in_db 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$tmp"

# Restore into a scratch database; alembic_version proves it is really the app's data
in_db "dropdb -U \"\$POSTGRES_USER\" --if-exists $check && createdb -U \"\$POSTGRES_USER\" $check"
in_db "pg_restore -U \"\$POSTGRES_USER\" -d $check --exit-on-error" <"$tmp"
version=$(in_db "psql -U \"\$POSTGRES_USER\" -d $check -v ON_ERROR_STOP=1 -qtAc 'select version_num from alembic_version'")
[ -n "$version" ] || { echo "Backup has no schema version" >&2; exit 1; }

# Never overwrite: a restore backs up first, maybe in the same second as the file it restores.
# ln fails if the name exists (mv would replace it).
until file="$dir/travelai-$(date +%Y%m%d-%H%M%S).dump" && ln "$tmp" "$file" 2>/dev/null; do
  [ -e "$file" ] || { echo "Cannot write $file" >&2; exit 1; }
  sleep 1
done
# Only after a good backup, and only files this script made. Names sort by date.
find "$dir" -maxdepth 1 -name 'travelai-*.dump' | sort -r | tail -n +"$((keep + 1))" |
  while IFS= read -r old; do rm -- "$old"; done

echo "Backup verified: $file ($(du -h "$file" | cut -f1), schema $version)"
