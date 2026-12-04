#!/usr/bin/env bash
set -euo pipefail

UNIT_DIR="/etc/systemd/system"
TIMERS=(
    "obsidian-bridge@docx.timer"
    "obsidian-bridge@gcal.timer"
    "obsidian-bridge@lablog.timer"
)

if [[ "${EUID}" -ne 0 ]]; then
    echo "Error: Please run as root (e.g. sudo $0)." >&2
    exit 1
fi

for timer in "${TIMERS[@]}"; do
    systemctl disable --now "${timer}" 2>/dev/null || true
    rm -f "${UNIT_DIR}/${timer}"
done

rm -f "${UNIT_DIR}/obsidian-bridge@.service"
systemctl daemon-reload

echo "Removed obsidian-bridge systemd units from ${UNIT_DIR}."
