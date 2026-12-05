#!/usr/bin/env python3
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", required=True)
    parser.add_argument("--split", default="test")
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("others", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    print("Note: PathRAG Origin adapter is configured for the Comprehensive Generation Benchmark.")
    print("Batch Retrieval Benchmark support is pending.")

    report = {
        "error": "Not implemented for BEIR. Use Comprehensive Benchmark tab.",
        "metrics": {"ndcg": {}, "map": {}, "recall": {}, "precision": {}},
    }

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    with args.output_json.open("w", encoding="utf-8") as f:
        json.dump(report, f)


if __name__ == "__main__":
    main()
