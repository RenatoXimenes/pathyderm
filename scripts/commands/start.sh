#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
cd "$script_dir/../.."
mkdir -p logs
pid_file="$PWD/logs/start.pid"

if [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file")" 2>/dev/null; then
    echo "Pathyderm is already running. Use make stop before restarting." >&2
    exit 1
fi
printf '%s\n' "$$" > "$pid_file"

"$script_dir/start-api.sh" &
api_pid=$!
"$script_dir/start-ui.sh" &
ui_pid=$!

cleanup() {
    kill "$api_pid" "$ui_pid" 2>/dev/null || true
    wait "$api_pid" "$ui_pid" 2>/dev/null || true
    rm -f "$pid_file"
}
trap cleanup EXIT
trap 'exit 0' INT TERM
wait -n "$api_pid" "$ui_pid"
