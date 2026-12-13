#!/usr/bin/env python3
"""Run: python3 Lab29/main.py --help"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Lab29.benchmark import VARIANTS
from Lab29.runner import markdown_report, run


def main():
    parser = argparse.ArgumentParser(description="Day29 sequential local Ollama optimization benchmark")
    parser.add_argument("--url", default="http://localhost:11434")
    parser.add_argument("--timeout", type=float, default=60, help="Per-request total deadline, seconds")
    parser.add_argument("--output", type=Path, default=Path("Lab29/results/local"))
    parser.add_argument("--variants", nargs="+", choices=[v["name"] for v in VARIANTS])
    parser.add_argument("--list", action="store_true", help="Print matrix offline; no API calls")
    parser.add_argument("--simulate", action="store_true", help="Explicit synthetic offline demo; not real measurements")
    parser.add_argument("--report", type=Path, help="Replay a saved JSON report offline")
    args = parser.parse_args()
    if args.list:
        print(json.dumps(VARIANTS, indent=2))
        return
    if args.report:
        print(markdown_report(json.loads(args.report.read_text())))
        return
    if args.simulate:
        from Lab29.simulation import run_simulation
        run_simulation(args.output)
        return
    selected = [v for v in VARIANTS if args.variants is None or v["name"] in args.variants]
    run(args.output, args.url, args.timeout, selected)


if __name__ == "__main__":
    main()
