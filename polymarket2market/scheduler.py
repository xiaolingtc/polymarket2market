"""
Scheduler daemon: runs the full discovery → fetch → analyse → signal pipeline
on a configurable interval (default 15 minutes).

    python -m polymarket2market.scheduler          # foreground
    python -m polymarket2market.scheduler --daemon  # background (nohup)

The scheduler:
1. Auto-discovers Polymarket <-> market pairs (full rescan every N cycles)
2. Fetches recent price data for each pair
3. Runs cross-correlation + Granger causality analysis
4. Detects and stores actionable signals
5. Outputs a summary report each cycle
"""

import signal as os_signal
import sys
import time
import traceback
from datetime import datetime, timezone
from typing import Optional

from .analysis.correlation import CorrelationAnalyzer
from .discovery import MarketDiscovery, MarketPair
from .fetchers.crypto import CryptoFetcher
from .fetchers.polymarket import PolymarketFetcher
from .fetchers.stock import StockFetcher
from .signals import Signal, SignalDetector
from .store import Store


class Scheduler:
    """Periodic analysis scheduler."""

    def __init__(
        self,
        interval_seconds: int = 900,          # 15 minutes
        rescan_every_n_cycles: int = 4,        # Full re-discovery every ~1 hour
        lookback_days: int = 14,               # How much history to analyse
        max_pairs_per_cycle: int = 50,          # Cap to avoid rate limits
        db_path: str = "polymarket2market.db",
        report_dir: str = "reports",
    ):
        self.interval = interval_seconds
        self.rescan_every = rescan_every_n_cycles
        self.lookback_days = lookback_days
        self.max_pairs = max_pairs_per_cycle
        self.report_dir = report_dir

        # Components
        self.discovery = MarketDiscovery()
        self.analyzer = CorrelationAnalyzer()
        self.signal_detector = SignalDetector()
        self.poly_fetcher = PolymarketFetcher()
        self.stock_fetcher = StockFetcher()
        self.crypto_fetcher = CryptoFetcher()
        self.store = Store(db_path)

        # State
        self._cycle = 0
        self._pairs: list[MarketPair] = []
        self._running = True

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self):
        """Run the scheduler loop. Blocks until interrupted."""
        self._setup_signal_handlers()
        _log("Scheduler started", f"interval={self.interval}s, "
             f"rescan_every={self.rescan_every} cycles, "
             f"lookback={self.lookback_days}d")

        while self._running:
            cycle_start = time.time()
            self._cycle += 1
            _log(f"Cycle #{self._cycle}", "starting")

            try:
                self._run_cycle()
            except KeyboardInterrupt:
                break
            except Exception as e:
                _log("ERROR", f"Cycle failed: {e}")
                traceback.print_exc()

            elapsed = time.time() - cycle_start
            sleep_time = max(0, self.interval - elapsed)
            _log(f"Cycle #{self._cycle}",
                 f"done in {elapsed:.1f}s, sleeping {sleep_time:.0f}s")

            if sleep_time > 0 and self._running:
                time.sleep(sleep_time)

        _log("Scheduler", "stopped")
        self.store.close()

    def run_once(self):
        """Run a single cycle (useful for testing / cron jobs)."""
        self._cycle += 1
        self._run_cycle()
        self.store.close()

    # ------------------------------------------------------------------
    # Single cycle
    # ------------------------------------------------------------------

    def _run_cycle(self):
        # Step 1: Discover or reuse pairs
        if not self._pairs or (self._cycle % self.rescan_every == 1):
            _log("Discovery", "scanning Polymarket for market pairs...")
            self._pairs = self.discovery.scan(limit_per_keyword=20)
            for p in self._pairs:
                self.store.upsert_pair(p)
            _log("Discovery", f"found {len(self._pairs)} pairs")
        else:
            _log("Discovery", f"reusing {len(self._pairs)} cached pairs")

        if not self._pairs:
            _log("Discovery", "no pairs found, skipping analysis")
            return

        # Step 2 + 3: Fetch data & analyse each pair
        pairs_to_run = self._pairs[:self.max_pairs]
        signals: list[Signal] = []
        analysed = 0
        skipped = 0

        for pair in pairs_to_run:
            try:
                sig = self._analyse_pair(pair)
                analysed += 1
                if sig:
                    signals.append(sig)
                    self.store.save_signal(sig)
            except Exception as e:
                skipped += 1
                _log("WARN", f"Pair {pair.asset_id} failed: {e}")
                continue

        _log("Analysis",
             f"{analysed} pairs analysed, {skipped} skipped, "
             f"{len(signals)} signals detected")

        # Step 4: Output report
        self._output_report(signals)

    def _analyse_pair(self, pair: MarketPair) -> Optional[Signal]:
        """Fetch data, run analysis, detect signal for one pair."""

        # Fetch Polymarket data
        from datetime import timedelta
        start_ts = int(
            (datetime.now(timezone.utc) - timedelta(days=self.lookback_days)).timestamp()
        )
        poly_series = self.poly_fetcher.get_full_price_history(
            pair.poly_token_id, start_ts=start_ts, interval="1h"
        )
        if poly_series.empty or len(poly_series) < 10:
            return None

        # Fetch market data
        if pair.asset_type == "crypto":
            market_series = self.crypto_fetcher.get_close_series(
                pair.asset_id, days=self.lookback_days
            )
        elif pair.asset_type == "stock":
            start_str = (
                datetime.now(timezone.utc) - timedelta(days=self.lookback_days)
            ).strftime("%Y-%m-%d")
            market_series = self.stock_fetcher.get_close_series(
                pair.asset_id, start=start_str, interval="1h"
            )
        else:
            return None

        if market_series.empty or len(market_series) < 10:
            return None

        # Align & analyse
        aligned = self.analyzer.align_series(poly_series, market_series, resample="1h")
        if len(aligned) < 20:
            return None

        result = self.analyzer.analyse(
            poly_series, market_series,
            poly_label=pair.poly_question[:60],
            market_label=pair.asset_label,
            resample="1h",
            max_lag=48,
            granger_max_lag=12,
        )

        # Store analysis run
        self.store.save_analysis(pair, result, len(aligned))

        # Detect signal
        signal = self.signal_detector.detect(result, pair, aligned)

        # Rate limit
        time.sleep(0.3)

        return signal

    # ------------------------------------------------------------------
    # Report output
    # ------------------------------------------------------------------

    def _output_report(self, signals: list[Signal]):
        """Print and save the signal report."""
        now = datetime.now(timezone.utc)
        header = (
            f"\n{'='*78}\n"
            f"  POLYMARKET → MARKET SIGNAL REPORT\n"
            f"  {now.strftime('%Y-%m-%d %H:%M:%S UTC')}  |  Cycle #{self._cycle}\n"
            f"{'='*78}\n"
        )
        print(header)

        if not signals:
            print("  No actionable signals detected this cycle.\n")
        else:
            # Group by strength
            strong = [s for s in signals if s.strength == "strong"]
            moderate = [s for s in signals if s.strength == "moderate"]
            weak = [s for s in signals if s.strength == "weak"]

            if strong:
                print("  ★ STRONG SIGNALS:")
                for s in strong:
                    print(f"    {s}")
                print()

            if moderate:
                print("  ◆ MODERATE SIGNALS:")
                for s in moderate:
                    print(f"    {s}")
                print()

            if weak:
                print("  ○ WEAK SIGNALS:")
                for s in weak:
                    print(f"    {s}")
                print()

        # Summary stats
        total_pairs = len(self._pairs)
        print(f"  Tracked pairs: {total_pairs}")
        print(f"  Signals this cycle: {len(signals)} "
              f"(strong={len([s for s in signals if s.strength == 'strong'])}, "
              f"moderate={len([s for s in signals if s.strength == 'moderate'])}, "
              f"weak={len([s for s in signals if s.strength == 'weak'])})")
        print(f"{'='*78}\n")

        # Save to file
        self._save_report_file(signals, now)

    def _save_report_file(self, signals: list[Signal], now: datetime):
        """Save report as markdown file."""
        import os
        os.makedirs(self.report_dir, exist_ok=True)

        filename = f"{now.strftime('%Y-%m-%d_%H%M')}_signals.md"
        filepath = os.path.join(self.report_dir, filename)

        lines = [
            f"# Signal Report — {now.strftime('%Y-%m-%d %H:%M UTC')}",
            f"",
            f"Cycle #{self._cycle} | {len(self._pairs)} tracked pairs | "
            f"{len(signals)} signals",
            "",
        ]

        if signals:
            lines.append("## Signals")
            lines.append("")
            lines.append("| Strength | Direction | Asset | Lag | Corr | Granger | Implication |")
            lines.append("|----------|-----------|-------|-----|------|---------|-------------|")

            for s in sorted(signals, key=lambda x: {"strong": 0, "moderate": 1, "weak": 2}[x.strength]):
                direction_icon = {"bullish": "▲", "bearish": "▼", "neutral": "─"}[s.direction.value]
                granger_str = f"p={s.granger_best_p:.3f}" if s.granger_significant else "n.s."
                lines.append(
                    f"| {s.strength} | {direction_icon} {s.direction.value} | "
                    f"{s.pair.asset_label} | {s.best_lag:+d}h | "
                    f"{s.best_lag_corr:+.3f} | {granger_str} | "
                    f"{s.implication} |"
                )
            lines.append("")

        # Per-pair detail
        lines.append("## Tracked Pairs")
        lines.append("")
        categories = {}
        for p in self._pairs[:self.max_pairs]:
            categories.setdefault(p.category, []).append(p)

        for cat, pairs in sorted(categories.items()):
            lines.append(f"### {cat.title()}")
            for p in pairs[:10]:
                lines.append(f"- **{p.asset_label}** ← _{p.poly_question[:80]}_")
            if len(pairs) > 10:
                lines.append(f"- _...and {len(pairs)-10} more_")
            lines.append("")

        with open(filepath, "w") as f:
            f.write("\n".join(lines))

        _log("Report", f"saved to {filepath}")

    # ------------------------------------------------------------------
    # Graceful shutdown
    # ------------------------------------------------------------------

    def _setup_signal_handlers(self):
        os_signal.signal(os_signal.SIGINT, self._handle_stop)
        os_signal.signal(os_signal.SIGTERM, self._handle_stop)

    def _handle_stop(self, signum, frame):
        _log("Scheduler", f"received signal {signum}, stopping...")
        self._running = False


def _log(component: str, message: str):
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[{ts}] [{component}] {message}")
