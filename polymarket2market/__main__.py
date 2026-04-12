"""
Allow running the scheduler with: python -m polymarket2market

Usage:
    python -m polymarket2market                     # Run continuous (15min interval)
    python -m polymarket2market --once              # Run one cycle and exit
    python -m polymarket2market --interval 300      # Custom interval (seconds)
    python -m polymarket2market --lookback 7        # Days of history to analyse
"""

import argparse

from .scheduler import Scheduler


def main():
    parser = argparse.ArgumentParser(
        description="Polymarket → Market correlation monitor",
    )
    parser.add_argument(
        "--interval", type=int, default=900,
        help="Seconds between cycles (default: 900 = 15 minutes)",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Run a single cycle and exit",
    )
    parser.add_argument(
        "--lookback", type=int, default=14,
        help="Days of price history to analyse (default: 14)",
    )
    parser.add_argument(
        "--max-pairs", type=int, default=50,
        help="Max pairs to analyse per cycle (default: 50)",
    )
    parser.add_argument(
        "--rescan-every", type=int, default=4,
        help="Full market re-discovery every N cycles (default: 4 = ~1h)",
    )
    parser.add_argument(
        "--db", type=str, default="polymarket2market.db",
        help="SQLite database path",
    )
    parser.add_argument(
        "--reports", type=str, default="reports",
        help="Directory for signal report files",
    )

    args = parser.parse_args()

    scheduler = Scheduler(
        interval_seconds=args.interval,
        rescan_every_n_cycles=args.rescan_every,
        lookback_days=args.lookback,
        max_pairs_per_cycle=args.max_pairs,
        db_path=args.db,
        report_dir=args.reports,
    )

    if args.once:
        scheduler.run_once()
    else:
        scheduler.run()


if __name__ == "__main__":
    main()
