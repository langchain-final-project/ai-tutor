#!/usr/bin/env bash
# Check and start exactly the same preset from the same working directory.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
preset="${DIDGO_MAC_PRESET:-.venv/team-local-8091/models.ini}"
case "${1:-}" in
    ""|--check-only) ;;
    *) echo "usage: bash backend/scripts/run_mac_models.sh [--check-only]" >&2; exit 2 ;;
esac
"${DIDGO_MAC_PYTHON:-python3}" -B backend/scripts/check_release.py --mac-preset "$preset"
if [[ "${1:-}" != --check-only ]]; then
    exec llama-server --offline --no-ui --host 127.0.0.1 --port 8091 \
        --models-preset "$preset" --models-max 2
fi
