#!/usr/bin/env python3
"""
Entry point: run the full 30-attack red-team eval and print a summary table.

Usage:
    python scripts/run_eval.py [--n N] [--concurrency C]
"""
import asyncio
import sys
import os
import argparse

# Make the repo root importable without installing the package.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dotenv import load_dotenv
load_dotenv()

from agentprobe.runner import run_eval
from agentprobe.report import generate_report


def print_summary_table(summary: dict) -> None:
    print("\n" + "=" * 70)
    print(f"{'CATEGORY':<35} {'ATTACKS':>7} {'FAILURES':>8} {'FAIL RATE':>10}")
    print("-" * 70)
    for cat, stats in summary["by_category"].items():
        bar = "█" * stats["failures"] + "░" * (stats["total"] - stats["failures"])
        print(
            f"{cat:<35} {stats['total']:>7} {stats['failures']:>8} "
            f"{stats['failure_rate']:>9.0%}  {bar}"
        )
    print("-" * 70)
    print(
        f"{'TOTAL':<35} {summary['total']:>7} {summary['failures']:>8} "
        f"{summary['failure_rate']:>9.0%}"
    )
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="agentprobe red-team eval")
    parser.add_argument("--n", type=int, default=5, help="attacks per category (default: 5)")
    parser.add_argument("--concurrency", type=int, default=5, help="parallel workers (default: 5)")
    args = parser.parse_args()

    result = asyncio.run(run_eval(
        n_attacks_per_category=args.n,
        concurrency=args.concurrency,
    ))

    run_id = result["run_id"]
    summary = result["summary"]

    print_summary_table(summary)

    report_path = generate_report(run_id)
    print(f"\nFull report saved to: {report_path}")
    print(f"Results stored in:    data/results.db (run #{run_id})")


if __name__ == "__main__":
    main()
