#!/usr/bin/env python3
"""
Polymarket ↔ Market Lead-Lag Analysis — Entry Point

Usage examples
--------------

1. Discover Polymarket markets for "bitcoin":
   python run_analysis.py discover bitcoin

2. Run analysis for a known pair (requires a Polymarket token ID):
   python run_analysis.py known bitcoin --token-id <CLOB_TOKEN_ID> --days 30

3. Run a custom pair (Polymarket token vs any stock/crypto):
   python run_analysis.py custom <CLOB_TOKEN_ID> crypto bitcoin --days 30
   python run_analysis.py custom <CLOB_TOKEN_ID> stock SPY --days 30

4. Scan all known pairs to find matching Polymarket markets:
   python run_analysis.py scan --days 30
"""

import argparse
import json
import sys

from polymarket2market.pipeline import Pipeline
from polymarket2market.config import KNOWN_MARKET_PAIRS


def cmd_discover(args):
    """Search Polymarket for markets matching keywords."""
    pipeline = Pipeline()
    keywords = args.keywords
    print(f"Searching Polymarket for keywords: {keywords}\n")

    markets = pipeline.discover_polymarket_tokens(keywords, limit=args.limit)

    if not markets:
        print("No markets found.")
        return

    for i, m in enumerate(markets, 1):
        print(f"[{i}] {m['question']}")
        print(f"    condition_id: {m['condition_id']}")
        if m["tokens"]:
            for outcome, tid in m["tokens"].items():
                print(f"    {outcome}: {tid}")
        print()


def cmd_known(args):
    """Run analysis for a known market pair."""
    pipeline = Pipeline()
    print(f"Running analysis for pair '{args.pair}' with token {args.token_id}")
    print(f"Fetching {args.days} days of data...\n")

    results = pipeline.run_known_pair(
        pair_key=args.pair,
        token_id=args.token_id,
        days=args.days,
        output_dir=args.output,
    )
    print(f"\nCompleted. {len(results)} pair(s) analysed.")
    print(f"Plots saved to: {args.output}/")


def cmd_custom(args):
    """Run analysis for a custom pair."""
    pipeline = Pipeline()
    print(f"Custom analysis: Polymarket token {args.token_id}")
    print(f"  vs {args.market_type}({args.market_id}), {args.days} days\n")

    pipeline.run_custom(
        poly_token_id=args.token_id,
        market_type=args.market_type,
        market_id=args.market_id,
        days=args.days,
        output_dir=args.output,
    )
    print(f"\nPlots saved to: {args.output}/")


def cmd_scan(args):
    """Scan all known pairs — discover matching Polymarket markets."""
    pipeline = Pipeline()
    print("Scanning all known market pairs for active Polymarket markets...\n")

    for pair_key, pair_info in KNOWN_MARKET_PAIRS.items():
        print(f"--- {pair_key} ---")
        keywords = pair_info["keywords"]
        markets = pipeline.discover_polymarket_tokens(keywords, limit=10)

        if not markets:
            print("  No active markets found.\n")
            continue

        for m in markets:
            print(f"  [{m['condition_id'][:12]}...] {m['question']}")
            for outcome, tid in m["tokens"].items():
                print(f"      {outcome}: {tid}")
        print()


def main():
    parser = argparse.ArgumentParser(
        description="Analyse lead-lag relationships between Polymarket and financial markets.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # discover
    p_disc = sub.add_parser("discover", help="Search Polymarket for matching markets")
    p_disc.add_argument("keywords", nargs="+", help="Keywords to search for")
    p_disc.add_argument("--limit", type=int, default=20)
    p_disc.set_defaults(func=cmd_discover)

    # known
    p_known = sub.add_parser("known", help="Analyse a known market pair")
    p_known.add_argument("pair", choices=list(KNOWN_MARKET_PAIRS.keys()))
    p_known.add_argument("--token-id", required=True, help="Polymarket CLOB token ID")
    p_known.add_argument("--days", type=int, default=30)
    p_known.add_argument("--output", default="output")
    p_known.set_defaults(func=cmd_known)

    # custom
    p_custom = sub.add_parser("custom", help="Analyse a custom Polymarket vs market pair")
    p_custom.add_argument("token_id", help="Polymarket CLOB token ID")
    p_custom.add_argument("market_type", choices=["stock", "crypto"])
    p_custom.add_argument("market_id", help="Ticker (stock) or CoinGecko ID (crypto)")
    p_custom.add_argument("--days", type=int, default=30)
    p_custom.add_argument("--output", default="output")
    p_custom.set_defaults(func=cmd_custom)

    # scan
    p_scan = sub.add_parser("scan", help="Scan all known pairs for active Polymarket markets")
    p_scan.add_argument("--days", type=int, default=30)
    p_scan.set_defaults(func=cmd_scan)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
