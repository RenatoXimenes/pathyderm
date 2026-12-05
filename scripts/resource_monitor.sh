#!/bin/bash
# Resource Monitor for PathRAG
# Logs CPU, Memory and process info every 10 seconds to logs/resources.log

LOG_FILE="${1:-logs/resources.log}"
INTERVAL="${2:-10}"

echo "=============================================" > "$LOG_FILE"
echo "PathRAG Resource Monitor - Started $(date)" >> "$LOG_FILE"
echo "Interval: ${INTERVAL}s | Log: $LOG_FILE" >> "$LOG_FILE"
echo "=============================================" >> "$LOG_FILE"

while true; do
    TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
    
    # System-wide stats
    TOTAL_CPU=$(top -bn1 | head -3 | grep "Cpu" | awk '{print $2+$4}')
    MEM_INFO=$(free -m | awk 'NR==2{printf "Used: %sMB / %sMB (%.1f%%)", $3, $2, $3*100/$2}')
    SWAP_INFO=$(free -m | awk 'NR==3{if($2>0) printf "Swap: %sMB / %sMB", $3, $2; else printf "Swap: disabled"}')
    
    # Process-specific: Python (API), bun (OpenCode), node (UI)
    PYTHON_STATS=$(ps aux | grep "[p]ython.*run\.py\|[u]vicorn.*pathrag" | head -1 | awk '{printf "PID:%s CPU:%.1f%% MEM:%.1f%% RSS:%sKB", $2, $3, $4, $6}')
    BUN_STATS=$(ps aux | grep "[b]un.*serve\|[b]un.*opencode\|[o]pencode.*serve" | head -1 | awk '{printf "PID:%s CPU:%.1f%% MEM:%.1f%% RSS:%sKB", $2, $3, $4, $6}')
    NODE_STATS=$(ps aux | grep "[n]ode.*react-scripts\|[n]ode.*webpack\|[y]arn.*start" | head -1 | awk '{printf "PID:%s CPU:%.1f%% MEM:%.1f%% RSS:%sKB", $2, $3, $4, $6}')
    
    # Count active connections (suppress errors cleanly)
    API_CONNS=$(ss -tnp 2>/dev/null | grep -c ":8000" 2>/dev/null || echo "0")
    OC_CONNS=$(ss -tnp 2>/dev/null | grep -c ":4096" 2>/dev/null || echo "0")
    
    # Write log entry (all in one block, no stray characters)
    printf -- "--- %s ---\n" "$TIMESTAMP" >> "$LOG_FILE"
    printf "  System  | CPU: %s%% | %s | %s\n" "${TOTAL_CPU:-?}" "$MEM_INFO" "$SWAP_INFO" >> "$LOG_FILE"
    printf "  API     | %s\n" "${PYTHON_STATS:-not running}" >> "$LOG_FILE"
    printf "  OpenCode| %s\n" "${BUN_STATS:-not running}" >> "$LOG_FILE"
    printf "  UI/Node | %s\n" "${NODE_STATS:-not running}" >> "$LOG_FILE"
    printf "  Conns   | API(:8000): %s | OpenCode(:4096): %s\n" "$API_CONNS" "$OC_CONNS" >> "$LOG_FILE"
    
    sleep "$INTERVAL"
done
