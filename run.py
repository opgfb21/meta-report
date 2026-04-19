#!/usr/bin/env python3
import argparse
import sys
from meta_report.orchestrator import run_pipeline

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="META Report v1.1 — Meta Ads → Google Sheets")
    parser.add_argument(
        "--min-spend", type=float, default=0.0,
        help="Skip campaigns with spend below this value (default: 0)"
    )
    args = parser.parse_args()

    try:
        result = run_pipeline(min_spend=args.min_spend)
        print(f"✅ Done: {result['spreadsheet_url']}")
        sys.exit(0)
    except Exception as e:
        print(f"❌ Failed: {e}", file=sys.stderr)
        sys.exit(1)
