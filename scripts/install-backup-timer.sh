#!/usr/bin/env bash
# Run backup-db.sh every day with a systemd user timer.
#
#   scripts/install-backup-timer.sh          install or update
#   scripts/install-backup-timer.sh remove
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

if [ "${1:-}" = remove ]; then
  systemctl --user disable --now travelai-backup.timer
  rm -f "$units/travelai-backup.service" "$units/travelai-backup.timer"
  systemctl --user daemon-reload
  exit
fi

mkdir -p "$units"
cat >"$units/travelai-backup.service" <<UNIT
[Unit]
Description=Back up the Travel-AI database
# After a boot Docker may not be ready yet, so retry a few times
StartLimitIntervalSec=2h
StartLimitBurst=5

[Service]
Type=oneshot
ExecStart="$repo/scripts/backup-db.sh"
Restart=on-failure
RestartSec=5min
UNIT
cat >"$units/travelai-backup.timer" <<UNIT
[Unit]
Description=Daily Travel-AI database backup

[Timer]
# Before the monitor's cleanup job (03:00 UTC, 11:00 in Taiwan)
OnCalendar=*-*-* 02:30:00 UTC
# Catch up when the computer was off or asleep
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now travelai-backup.timer
systemctl --user list-timers travelai-backup.timer --no-pager
