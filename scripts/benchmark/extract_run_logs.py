#!/usr/bin/env python3
"""
Extracts from `logs/PathRAG.log` only the entries of a single benchmark run.

Strategy: identifies blocks delimited by logger resets
("PathRAG instance initiated successively") and choose the latest
(or an interval via timestamps).

Uso:
  # Last run complete
  python scripts/benchmark/extract_run_logs.py

  # Run in specific time window
  python scripts/benchmark/extract_run_logs.py --since '2026-05-04 21:30:00'

  # Filter only our SOTA-2026 tags
  python scripts/benchmark/extract_run_logs.py --markers
"""

from __future__ import annotations

import argparse
import re
from datetime import datetime
from pathlib import Path

LOG_PATH = Path("logs/PathRAG.log")

SOTA_MARKERS = (
    "[SOTA-2026]",
    "[SynthesisV2]",
    "[LateExpansion]",
    "[CitationResolver]",
    "[QueryDecomp]",
    "[Decomp]",
    "[HubAware]",
    "[MMR-EntityOnly]",
    "[ContextExpansion]",
    "[SaliencyFilter]",
    "[BM25",
    "[FinalChunks]",
    "[QuerySummary]",
    "[RetrievalConfig]",
)

TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")


def parse_ts(line: str) -> datetime | None:
    m = TS_RE.match(line)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def find_last_run_start(lines: list[str]) -> int:
    """Returns the index of the line that marks the beginning of the last run."""
    last_init = 0
    for i, line in enumerate(lines):
        if "Logger initialized for working directory" in line:
            last_init = i
    return last_init


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", default=str(LOG_PATH), help="caminho do PathRAG.log")
    parser.add_argument(
        "--since",
        help="filtrar entradas a partir de timestamp (formato: YYYY-MM-DD HH:MM:SS)",
    )
    parser.add_argument(
        "--markers",
        action="store_true",
        help="filtrar apenas linhas com marcadores SOTA-2026 conhecidos",
    )
    parser.add_argument(
        "--out",
        help="salvar em arquivo (senão, stdout)",
    )
    args = parser.parse_args()

    log_path = Path(args.log)
    if not log_path.exists():
        print(f"ERROR: {log_path} não encontrado")
        return 2

    lines = log_path.read_text().splitlines()
    if not lines:
        print("(log vazio)")
        return 0

    if args.since:
        try:
            since_ts = datetime.strptime(args.since, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            print(f"ERROR: --since deve ser 'YYYY-MM-DD HH:MM:SS', recebido: {args.since}")
            return 2
        filtered = []
        for line in lines:
            ts = parse_ts(line)
            if ts is None:
                # follow-up line (multiline log) — previous timestamp inherits
                if filtered:
                    filtered.append(line)
                continue
            if ts >= since_ts:
                filtered.append(line)
        lines = filtered
    else:
        start_idx = find_last_run_start(lines)
        lines = lines[start_idx:]

    if args.markers:
        kept = []
        for line in lines:
            if any(m in line for m in SOTA_MARKERS):
                kept.append(line)
        lines = kept

    output = "\n".join(lines)
    if args.out:
        Path(args.out).write_text(output)
        print(f"Salvo em {args.out} ({len(lines)} linhas)")
    else:
        print(output)


if __name__ == "__main__":
    main()
