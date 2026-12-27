#!/usr/bin/env bash
# Replace the database with a backup. The current data is backed up first.
#
#   scripts/restore-db.sh <file.dump>          asks for confirmation
#   scripts/restore-db.sh --yes <file.dump>
set -euo pipefail
yes=
if [ "${1:-}" = --yes ]; then yes=1; shift; fi
[ $# -eq 1 ] && [ -f "$1" ] || { echo "Usage: $0 [--yes] <file.dump>" >&2; exit 2; }
file=$(realpath "$1")
cd "$(dirname "$0")/.."

if [ -z "$yes" ]; then
  answer=
  read -r -p "Replace the current database with $(basename "$file")? Type yes: " answer || true
  [ "$answer" = yes ] || { echo "Cancelled"; exit 1; }
fi

db="${DB_CONTAINER:-$(docker compose ps -q db)}"
[ -n "$db" ] || { echo "The database container is not running" >&2; exit 1; }
in_db() { docker exec -i -e PGOPTIONS="-c client_min_messages=warning" "$db" sh -c "$1"; }

# Keep every old backup here: pruning could remove the very file being restored
BACKUP_KEEP=1000000 ./scripts/backup-db.sh

new=travelai_restore_new
trap 'in_db "dropdb -U \"\$POSTGRES_USER\" --if-exists $new" >/dev/null 2>&1 || true' EXIT

# Restore next to the live database; it is replaced only if this succeeds
in_db "dropdb -U \"\$POSTGRES_USER\" --if-exists $new && createdb -U \"\$POSTGRES_USER\" $new"
in_db "pg_restore -U \"\$POSTGRES_USER\" -d $new --exit-on-error" <"$file"

in_db "dropdb -U \"\$POSTGRES_USER\" --force \"\$POSTGRES_DB\" &&
  psql -U \"\$POSTGRES_USER\" -d postgres -v ON_ERROR_STOP=1 -qc \"alter database $new rename to \\\"\$POSTGRES_DB\\\"\""

echo "Restored $file"
echo "If the backup is older than the code, apply migrations: docker compose exec backend alembic upgrade head"
