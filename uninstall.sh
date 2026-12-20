#!/usr/bin/env bash
# Cleanly remove installed peergear CLI/menu/completion files.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "${EUID:-$(id -u)}" -ne 0 ]; then
    echo "ERROR: Administrator privileges required." >&2
    echo "  Fix: sudo ./uninstall.sh $*" >&2
    exit 3
fi

exec python3 -B "${REPO_DIR}/peergear" uninstall "$@"
