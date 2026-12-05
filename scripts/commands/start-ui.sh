#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../src/pathyderm/ui"
if [[ ! -d node_modules ]]; then
    npm ci --legacy-peer-deps
fi

if [[ -z "${REACT_APP_API_URL:-}" && -n "${API_PORT:-}" ]]; then
    export REACT_APP_API_URL="http://localhost:$API_PORT"
fi
exec npm start
