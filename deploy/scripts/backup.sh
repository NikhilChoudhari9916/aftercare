#!/usr/bin/env bash
# Nightly backup of AfterCare's data (ADR-0067). Run by aftercare-backup.timer as the aftercare user.
#
# It copies the SQLite database safely while the app runs, plus the uploaded PDFs and search
# indexes. The alert outbox is left out. Backups older than KEEP_DAYS are deleted, so data a
# patient deleted (or that expired after 30 days, ADR-0062) is gone from backups within a week.
# These backups sit on the same disk; copy one off the server before any risky change.
set -euo pipefail

ROOT=/srv/aftercare
DATA="$ROOT/data"
BACKUPS="$ROOT/backups"
KEEP_DAYS=7
stamp="$(date -u +%Y-%m-%dT%H%MZ)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [[ ! -f "$DATA/aftercare.db" ]]; then
  echo "No database yet; nothing to back up."
  exit 0
fi

sqlite3 "$DATA/aftercare.db" ".backup '$work/aftercare.db'"
tar -czf "$BACKUPS/aftercare-$stamp.tar.gz" -C "$work" aftercare.db -C "$DATA" storage
chmod 600 "$BACKUPS/aftercare-$stamp.tar.gz"
find "$BACKUPS" -name 'aftercare-*.tar.gz' -mtime +"$KEEP_DAYS" -delete
echo "Backup written: aftercare-$stamp.tar.gz"
