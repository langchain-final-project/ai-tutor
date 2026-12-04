#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
export API_PORT=18000

compose() {
    docker --context desktop-linux compose -p didgo-local-mac \
        -f compose.yaml -f compose.solution-flow.yaml -f compose.local-mac.yaml "$@"
}

case "${1:-help}" in
    build)
        # Grant Buildx read access to both macOS spellings of this checkout path.
        checkout="$(pwd -P)"
        normalized="$(node -p 'process.cwd().normalize("NFC")')"
        compose build --print |
            docker --context desktop-linux buildx bake -f - --load \
                --allow "fs.read=$checkout" --allow "fs.read=$normalized"
        ;;
    up)
        compose up --no-build --wait --wait-timeout 180
        ;;
    status)
        compose ps
        compose exec -T api python - <<'PY'
import json
import os
from urllib.error import URLError
from urllib.request import urlopen

for label in ("QWEN", "OMNIEDU"):
    origin = os.environ[f"DIDGO_{label}_URL"].rstrip("/")
    model = os.environ[f"DIDGO_{label}_MODEL"]
    try:
        with urlopen(f"{origin}/models", timeout=5) as response:
            models = json.load(response)["data"]
    except URLError as error:
        raise SystemExit(f"{label} at {origin}: {error.reason}") from error
    if not any(item["id"] == model for item in models):
        raise SystemExit(f"{label} at {origin}: model {model} is unavailable")
    print(f"{label}: {model} at {origin}")
PY
        printf '\nAPI health\n'
        curl --fail --silent --show-error --max-time 5 http://127.0.0.1:18000/health
        printf '\nVite proxy health\n'
        curl --fail --silent --show-error --max-time 5 http://127.0.0.1:15173/api/health
        printf '\n'
        ;;
    logs)
        compose logs --tail 80 api
        ;;
    down)
        compose down
        ;;
    *)
        printf '%s\n' 'Usage: bash backend/scripts/local_mac_hybrid.sh {build|up|status|logs|down}'
        ;;
esac
