"""
High-level pipeline that ties fetchers and analysis together.

Usage:
    from polymarket2market.pipeline import Pipeline
    pipeline = Pipeline()
    results = pipeline.run_pair("bitcoin", days=30)
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import pandas as pd

from .analysis.correlation import CorrelationAnalyzer, LeadLagResult
from .analysis.visualize import save_all_plots
from .config import KNOWN_MARKET_PAIRS
from .fetchers.crypto import CryptoFetcher
from .fetchers.polymarket import PolymarketFetcher
from .fetchers.stock import StockFetcher


class Pipeline:
    """End-to-end pipeline: discover markets, fetch data, analyse, visualise."""

    def __init__(self):
        self.poly_fetcher = PolymarketFetcher()
        self.stock_fetcher = StockFetcher()
        self.crypto_fetcher = CryptoFetcher()
        self.analyzer = CorrelationAnalyzer()

    # ------------------------------------------------------------------
    # Data fetching helpers
    # ------------------------------------------------------------------

    def fetch_polymarket_series(
        self,
        token_id: str,
        days: int = 30,
        interval: str = "1h",
    ) -> pd.DataFrame:
        """Fetch Polymarket price history for a given CLOB token ID."""
        start_ts = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
        return self.poly_fetcher.get_full_price_history(
            token_id, start_ts=start_ts, interval=interval
        )

    def fetch_stock_series(
        self,
        ticker: str,
        days: int = 30,
        interval: str = "1h",
    ) -> pd.DataFrame:
        """Fetch stock close-price series."""
        start = datetime.now(timezone.utc) - timedelta(days=days)
        return self.stock_fetcher.get_close_series(
            ticker, start=start.strftime("%Y-%m-%d"), interval=interval
        )

    def fetch_crypto_series(
        self,
        coin_id: str,
        days: int = 30,
    ) -> pd.DataFrame:
        """Fetch crypto price series from CoinGecko."""
        return self.crypto_fetcher.get_close_series(coin_id, days=days)

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    def discover_polymarket_tokens(
        self, keywords: list[str], limit: int = 20
    ) -> list[dict]:
        """Search Polymarket for markets matching keywords.

        Returns a list of dicts with keys: question, conditionId, tokens, ...
        """
        markets = self.poly_fetcher.find_markets_by_keywords(keywords, limit=limit)
        enriched = []
        for m in markets:
            tokens = self.poly_fetcher.extract_token_ids(m)
            enriched.append({
                "question": m.get("question", m.get("title", "?")),
                "condition_id": m.get("conditionId", ""),
                "tokens": tokens,
                "raw": m,
            })
        return enriched

    # ------------------------------------------------------------------
    # Analysis
    # ------------------------------------------------------------------

    def analyse_pair(
        self,
        poly_series: pd.DataFrame,
        market_series: pd.DataFrame,
        poly_label: str,
        market_label: str,
        resample: str = "1h",
        max_lag: int = 72,
    ) -> tuple[LeadLagResult, pd.DataFrame]:
        """Run correlation analysis. Returns (result, aligned_df)."""
        aligned = self.analyzer.align_series(
            poly_series, market_series, resample=resample
        )
        result = self.analyzer.analyse(
            poly_series, market_series,
            poly_label=poly_label, market_label=market_label,
            resample=resample, max_lag=max_lag,
        )
        return result, aligned

    # ------------------------------------------------------------------
    # Full pipeline for a known pair
    # ------------------------------------------------------------------

    def run_known_pair(
        self,
        pair_key: str,
        token_id: str,
        days: int = 30,
        output_dir: str = "output",
    ) -> list[LeadLagResult]:
        """Run analysis for a known market pair (from config.KNOWN_MARKET_PAIRS).

        Parameters
        ----------
        pair_key : str
            Key in KNOWN_MARKET_PAIRS, e.g. "bitcoin".
        token_id : str
            The Polymarket CLOB token ID (Yes outcome) to analyse.
        days : int
            How many days of history to fetch.
        output_dir : str
            Where to save plots.

        Returns a list of LeadLagResult (one per stock/crypto ticker).
        """
        pair = KNOWN_MARKET_PAIRS.get(pair_key)
        if not pair:
            raise ValueError(
                f"Unknown pair key '{pair_key}'. "
                f"Available: {list(KNOWN_MARKET_PAIRS)}"
            )

        poly_series = self.fetch_polymarket_series(token_id, days=days)
        if poly_series.empty:
            print(f"[WARN] No Polymarket data for token {token_id}")
            return []

        results: list[LeadLagResult] = []

        # Against crypto
        for coin_id in pair.get("crypto_tickers", []):
            market_series = self.fetch_crypto_series(coin_id, days=days)
            if market_series.empty:
                print(f"[WARN] No crypto data for {coin_id}")
                continue
            res, aligned = self.analyse_pair(
                poly_series, market_series,
                poly_label=f"Polymarket({pair_key})",
                market_label=f"Crypto({coin_id})",
            )
            results.append(res)
            save_all_plots(res, aligned, output_dir=output_dir)
            print(CorrelationAnalyzer.summarise(res))
            print()

        # Against stocks
        for ticker in pair.get("stock_tickers", []):
            market_series = self.fetch_stock_series(ticker, days=days)
            if market_series.empty:
                print(f"[WARN] No stock data for {ticker}")
                continue
            res, aligned = self.analyse_pair(
                poly_series, market_series,
                poly_label=f"Polymarket({pair_key})",
                market_label=f"Stock({ticker})",
            )
            results.append(res)
            save_all_plots(res, aligned, output_dir=output_dir)
            print(CorrelationAnalyzer.summarise(res))
            print()

        return results

    # ------------------------------------------------------------------
    # Custom pair
    # ------------------------------------------------------------------

    def run_custom(
        self,
        poly_token_id: str,
        market_type: str,
        market_id: str,
        days: int = 30,
        output_dir: str = "output",
    ) -> LeadLagResult:
        """Run analysis for an arbitrary Polymarket token vs a market asset.

        Parameters
        ----------
        poly_token_id : str
            Polymarket CLOB token ID.
        market_type : str
            "stock" or "crypto".
        market_id : str
            Ticker symbol (stock) or CoinGecko ID (crypto).
        """
        poly_series = self.fetch_polymarket_series(poly_token_id, days=days)

        if market_type == "stock":
            market_series = self.fetch_stock_series(market_id, days=days)
        elif market_type == "crypto":
            market_series = self.fetch_crypto_series(market_id, days=days)
        else:
            raise ValueError(f"market_type must be 'stock' or 'crypto', got '{market_type}'")

        res, aligned = self.analyse_pair(
            poly_series, market_series,
            poly_label=f"Polymarket({poly_token_id[:12]}...)",
            market_label=f"{market_type.title()}({market_id})",
        )
        save_all_plots(res, aligned, output_dir=output_dir)
        print(CorrelationAnalyzer.summarise(res))
        return res
