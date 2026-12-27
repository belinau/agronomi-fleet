#!/usr/bin/env bash
# backup_hub.sh — online-consistent snapshot of the AgroNomi hub DB and identity.
# Uses sqlite3's .backup API (safe while the hub is writing; WAL-aware).
# Keeps KEEP_DAYS of snapshots. Run by agronomi-backup.timer (root).
set -euo pipefail

SRC_DIR=/opt/agronomi-fleet/documents
DEST=/var/backups/agronomi
KEEP_DAYS=14
STAMP=$(date +%Y%m%d-%H%M)

mkdir -p "${DEST}"
sqlite3 "${SRC_DIR}/farm_data.db" ".backup '${DEST}/farm_data-${STAMP}.db'"
cp "${SRC_DIR}/farm_hub.identity" "${DEST}/farm_hub.identity"
chmod 640 "${DEST}"/*.db "${DEST}/farm_hub.identity"
chown root:root "${DEST}"/*

# Prune: remove snapshots older than KEEP_DAYS
find "${DEST}" -name 'farm_data-*.db' -mtime +"${KEEP_DAYS}" -delete
