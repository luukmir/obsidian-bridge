#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
UNIT_DIR="/etc/systemd/system"
ENV_FILE=""
DRY_RUN=0

TIMERS=(
    "obsidian-bridge@docx.timer"
    "obsidian-bridge@gcal.timer"
    "obsidian-bridge@lablog.timer"
)

usage() {
    cat <<EOF
Usage: $(basename "$0") [options]

Install and enable obsidian-bridge systemd service template and timers.
Blog sync is manual-only and has no timer; trigger it with:
  sudo systemctl start obsidian-bridge@blog.service

Options:
  --repo-dir PATH   Path to obsidian-bridge repository (default: ${REPO_DIR})
  --env-file PATH   Path to .env file (default: <repo-dir>/.env)
  --unit-dir PATH   Target systemd unit directory (default: ${UNIT_DIR})
  --dry-run         Print rendered units and actions without modifying the system
  -h, --help        Show this help
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --repo-dir)
            REPO_DIR="$(cd -- "$2" && pwd)"
            shift 2
            ;;
        --env-file)
            ENV_FILE="$2"
            shift 2
            ;;
        --unit-dir)
            UNIT_DIR="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

ENV_FILE="${ENV_FILE:-${REPO_DIR}/.env}"
VENV_BIN="${REPO_DIR}/.venv/bin"
TEMPLATE_FILE="${REPO_DIR}/systemd/obsidian-bridge@.service.in"

if [[ ! -x "${VENV_BIN}/obsidian-bridge" ]]; then
    echo "Error: ${VENV_BIN}/obsidian-bridge not found. Run 'uv sync' in ${REPO_DIR} first." >&2
    exit 1
fi

if [[ ! -f "${ENV_FILE}" ]]; then
    echo "Error: .env file not found at ${ENV_FILE}" >&2
    exit 1
fi

if [[ ! -f "${TEMPLATE_FILE}" ]]; then
    echo "Error: Service template not found at ${TEMPLATE_FILE}" >&2
    exit 1
fi

escape_sed() {
    printf '%s' "$1" | sed -e 's/[\\/&|]/\\&/g'
}

rendered_service="$(
    sed \
        -e "s|@REPO_DIR@|$(escape_sed "${REPO_DIR}")|g" \
        -e "s|@VENV_BIN@|$(escape_sed "${VENV_BIN}")|g" \
        -e "s|@ENV_FILE@|$(escape_sed "${ENV_FILE}")|g" \
        "${TEMPLATE_FILE}"
)"

if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "=== [dry-run] ${UNIT_DIR}/obsidian-bridge@.service ==="
    printf '%s\n' "${rendered_service}"
    for timer in "${TIMERS[@]}"; do
        echo "=== [dry-run] Would copy ${REPO_DIR}/systemd/${timer} -> ${UNIT_DIR}/${timer} ==="
    done
    echo "=== [dry-run] Would run: systemctl daemon-reload && systemctl enable --now ${TIMERS[*]} ==="
    exit 0
fi

if [[ "${EUID}" -ne 0 ]]; then
    echo "Error: Please run as root (e.g. sudo $0)." >&2
    exit 1
fi

tmp_service="$(mktemp)"
trap 'rm -f "${tmp_service}"' EXIT
printf '%s\n' "${rendered_service}" > "${tmp_service}"

install -m 0644 "${tmp_service}" "${UNIT_DIR}/obsidian-bridge@.service"
for timer in "${TIMERS[@]}"; do
    install -m 0644 "${REPO_DIR}/systemd/${timer}" "${UNIT_DIR}/${timer}"
done

systemctl daemon-reload
systemctl enable --now "${TIMERS[@]}"

echo "Installed and enabled obsidian-bridge systemd timers:"
systemctl list-timers --all 'obsidian-bridge@*'
