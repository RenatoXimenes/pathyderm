#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."
pid_file=logs/start.pid
if [[ -f "$pid_file" ]] && read -r pid < "$pid_file" && [[ "$pid" =~ ^[1-9][0-9]*$ ]] &&
    [[ "$(ps -p "$pid" -o args=)" == *scripts/commands/start.sh ]]; then
    kill -TERM "$pid"
else
    echo "No Pathyderm process started by make start was found."
fi
