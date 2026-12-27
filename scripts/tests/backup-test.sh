#!/usr/bin/env bash
# Tests backup-db.sh and restore-db.sh against a throwaway PostgreSQL container.
set -euo pipefail
cd "$(dirname "$0")/.."

export DB_CONTAINER="travelai-backup-test-$$"
export BACKUP_DIR; BACKUP_DIR=$(mktemp -d)
trap 'docker rm -f "$DB_CONTAINER" >/dev/null 2>&1; rm -rf "$BACKUP_DIR"' EXIT

fail() { echo "FAIL: $1"; exit 1; }
sql() { docker exec "$DB_CONTAINER" psql -U app -d appdb -qtAc "$1"; }
files() { find "$BACKUP_DIR" -type f | wc -l; }

docker run -d --name "$DB_CONTAINER" -e POSTGRES_USER=app -e POSTGRES_PASSWORD=x \
  -e POSTGRES_DB=appdb postgres:16-alpine >/dev/null
# The image restarts once after init, so wait for TCP (the init server has none)
for _ in $(seq 30); do
  docker exec "$DB_CONTAINER" pg_isready -q -h 127.0.0.1 -U app -d appdb && break; sleep 1
done
sql "create table alembic_version(version_num text); insert into alembic_version values ('002');
     create table users(id int primary key, name text); insert into users values (1,'小明'),(2,'b')"

./backup-db.sh >/dev/null || fail "backup failed"
[ "$(files)" = 1 ] || fail "expected one backup file"
backup=$(find "$BACKUP_DIR" -name '*.dump')
[ "$(stat -c %a "$backup")" = 600 ] || fail "backup is readable by others"
[ "$(sql "select count(*) from pg_database where datname like '%check%'")" = 0 ] \
  || fail "check database left behind"
echo "ok backup created and verified"

# Two backups in the same second: the clock stands still for the first two calls
fake=$(mktemp -d)
cat >"$fake/date" <<SH
#!/bin/sh
echo x >>"$fake/calls"
if [ "\$(wc -l <"$fake/calls")" -le 2 ]; then echo 20200101-000000; else exec $(command -v date) "\$@"; fi
SH
chmod +x "$fake/date"
PATH="$fake:$PATH" ./backup-db.sh >/dev/null
first=$(sha256sum "$BACKUP_DIR/travelai-20200101-000000.dump")
sql "insert into users values (3,'c')"
PATH="$fake:$PATH" ./backup-db.sh >/dev/null
[ "$first" = "$(sha256sum "$BACKUP_DIR/travelai-20200101-000000.dump")" ] \
  || fail "a backup in the same second overwrote the previous one"
[ "$(files)" = 3 ] || fail "expected three backup files"
find "$BACKUP_DIR" -type f ! -path "$backup" -delete
rm -r "$fake"
echo "ok never overwrites a backup"

sql "delete from users; create table later(x int)"
./restore-db.sh "$backup" </dev/null >/dev/null 2>&1 && fail "restored without confirmation"
[ "$(sql 'select count(*) from users')" = 0 ] || fail "unconfirmed restore changed data"
echo "ok restore needs confirmation"

./restore-db.sh --yes "$backup" >/dev/null || fail "restore failed"
[ "$(sql 'select name from users order by id limit 1')" = 小明 ] || fail "data not restored"
[ "$(sql "select to_regclass('later') is null")" = t ] || fail "a table newer than the backup is still there"
[ "$(files)" = 2 ] || fail "current data was not backed up before the restore"
echo "ok restore brings the data back and first saves the current state"

for i in 1 2 3; do touch -d "$i days ago" "$BACKUP_DIR/travelai-2020010$i-000000.dump"; done
touch "$BACKUP_DIR/unrelated.txt"
BACKUP_KEEP=2 ./backup-db.sh >/dev/null
[ "$(find "$BACKUP_DIR" -name '*.dump' | wc -l)" = 2 ] || fail "old backups not removed"
[ -e "$BACKUP_DIR/unrelated.txt" ] || fail "removed a file that is not a backup"
echo "ok keeps the newest backups only"

before=$(files)
sql "drop table alembic_version"
BACKUP_KEEP=1 ./backup-db.sh >/dev/null 2>&1 && fail "accepted a database without the app's tables"
docker stop -t 1 "$DB_CONTAINER" >/dev/null
BACKUP_KEEP=1 ./backup-db.sh >/dev/null 2>&1 && fail "reported success with the database down"
[ "$(files)" = "$before" ] || fail "a failed backup changed the backup folder"
echo "ok failed backups are reported and keep the old ones"
