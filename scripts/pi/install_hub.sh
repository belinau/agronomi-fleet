#!/usr/bin/env bash
# install_hub.sh — Deploy the AgroNomi Fleet hub on the Raspberry Pi (biotop).
#
# Idempotent: safe to re-run after a repo sync or a config edit.  Run on the
# Pi as the service user (biotop), with passwordless sudo available.
#
#   bash /opt/agronomi-fleet/scripts/pi/install_hub.sh
#
# What it does:
#   1. Installs the hub in its own venv at /opt/agronomi-fleet/.venv.
#   2. Creates /var/lib/agronomi (DB + identity, survives repo re-syncs)
#      and installs the hub RNS config (backs up any existing config).
#   3. Installs and starts the systemd unit.
#
# Does NOT touch the legacy ~/.local RNS 0.9.6 install or ~/myenv.
#
# Rollback:
#   sudo systemctl disable --now agronomi-hub.service
#   cp ~/.reticulum/config.bak.<ts> ~/.reticulum/config

set -euo pipefail

REPO_DIR=/opt/agronomi-fleet
STATE_DIR=/var/lib/agronomi
UNIT_SRC="${REPO_DIR}/scripts/pi/agronomi-hub.service"
UNIT_DST=/etc/systemd/system/agronomi-hub.service
CONFIG_SRC="${REPO_DIR}/scripts/pi/hub-rns.conf"
UDEV_SRC="${REPO_DIR}/scripts/pi/99-agronomi-rnode.rules"
CONFIG_DST="$HOME/.reticulum/config"

log() { printf '  %s\n' "$*"; }
die() { printf '\n[install_hub] FAIL: %s\n' "$*" >&2; exit 1; }

# --- 0. Preconditions -------------------------------------------------------
[ "$(id -un)" = biotop ] || die "run as biotop (you are $(id -un))"
[ -f "${REPO_DIR}/documents/reticulum_ingest.py" ] || die "repo not synced to ${REPO_DIR}"
log "hub source: ${REPO_DIR}"

# --- 1. Python venv + dependencies -----------------------------------------
if [ ! -x "${REPO_DIR}/.venv/bin/python3" ]; then
  log "creating venv at ${REPO_DIR}/.venv"
  python3 -m venv "${REPO_DIR}/.venv"
fi
log "installing deps (rns, pyserial)"
"${REPO_DIR}/.venv/bin/pip" install --quiet --upgrade pip
"${REPO_DIR}/.venv/bin/pip" install --quiet -r "${REPO_DIR}/test_pipeline/requirements.txt"

# --- 2. State dir + RNS config ---------------------------------------------
sudo mkdir -p "${STATE_DIR}"
sudo chown biotop:biotop "${STATE_DIR}"
sudo chmod 750 "${STATE_DIR}"

mkdir -p "$HOME/.reticulum"
if [ -f "${CONFIG_DST}" ] && ! cmp -s "${CONFIG_SRC}" "${CONFIG_DST}"; then
  BACKUP="${CONFIG_DST}.bak.$(date +%Y%m%d%H%M%S)"
  cp "${CONFIG_DST}" "${BACKUP}"
  log "backed up existing config to ${BACKUP}"
fi
cp "${CONFIG_SRC}" "${CONFIG_DST}"
log "installed RNS config to ${CONFIG_DST}"

# --- 2b. udev rule: stable /dev/rnode symlink --------------------------------
sudo cp "${UDEV_SRC}" /etc/udev/rules.d/99-agronomi-rnode.rules
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=tty
log "installed udev rule -> /dev/rnode"

# --- 3. systemd unit ---------------------------------------------------------
sudo cp "${UNIT_SRC}" "${UNIT_DST}"
sudo systemctl daemon-reload
sudo systemctl enable --now agronomi-hub.service
sleep 3
sudo systemctl --no-pager --lines=8 status agronomi-hub.service || true

# --- 4. Verify --------------------------------------------------------------
if systemctl is-active --quiet agronomi-hub.service; then
  log "agronomi-hub.service is active"
else
  die "service did not stay up — see: journalctl -u agronomi-hub.service -n 50"
fi
