#!/usr/bin/env bash
# Build the single-file peergear release and install it cleanly to /usr/local/bin/peergear.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERSION="$(tr -d '\r\n ' < "${REPO_DIR}/VERSION")"
DIST_DIR="${REPO_DIR}/dist/v${VERSION}"
BUNDLE="${DIST_DIR}/peergear-v${VERSION}.sh"

if [ "${EUID:-$(id -u)}" -ne 0 ]; then
    echo "ERROR: Administrator privileges required." >&2
    echo "  Fix: sudo ./install.sh $*" >&2
    exit 3
fi

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required." >&2; exit 1; }
python3 -B "${REPO_DIR}/scripts/build.py" --cli-only --quiet
exec python3 -B "${BUNDLE}" install-cli "$@"
