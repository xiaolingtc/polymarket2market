"""
Fetch US stock / ETF data via yfinance.
"""

from datetime import datetime, timezone
from typing import Optional

import pandas as pd
import yfinance as yf


class StockFetcher:
    """Thin wrapper around yfinance for consistent DataFrame output."""

    @staticmethod
    def get_price_history(
        ticker: str,
        start: Optional[str | datetime] = None,
        end: Optional[str | datetime] = None,
        interval: str = "1h",
    ) -> pd.DataFrame:
        """Download OHLCV data and return a normalised DataFrame.

        Parameters
        ----------
        ticker : str
            Yahoo Finance symbol (e.g. "SPY", "COIN", "IBIT").
        start / end : str or datetime
            Date range.  Strings in "YYYY-MM-DD" format accepted.
        interval : str
            "1m", "5m", "15m", "30m", "1h", "1d", etc.

        Returns
        -------
        pd.DataFrame with columns: timestamp, open, high, low, close, volume
        """
        tk = yf.Ticker(ticker)
        df = tk.history(start=start, end=end, interval=interval)

        if df.empty:
            return pd.DataFrame(
                columns=["timestamp", "open", "high", "low", "close", "volume"]
            )

        df = df.reset_index()
        # yfinance returns "Datetime" or "Date" as index name
        time_col = [c for c in df.columns if "date" in c.lower() or "datetime" in c.lower()]
        if time_col:
            df = df.rename(columns={time_col[0]: "timestamp"})

        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        rename_map = {c: c.lower() for c in df.columns if c != "timestamp"}
        df = df.rename(columns=rename_map)

        keep = ["timestamp", "open", "high", "low", "close", "volume"]
        df = df[[c for c in keep if c in df.columns]]
        df = df.sort_values("timestamp").reset_index(drop=True)
        return df

    @staticmethod
    def get_close_series(
        ticker: str,
        start: Optional[str | datetime] = None,
        end: Optional[str | datetime] = None,
        interval: str = "1h",
    ) -> pd.DataFrame:
        """Convenience: return only timestamp + close price."""
        df = StockFetcher.get_price_history(ticker, start, end, interval)
        if df.empty:
            return pd.DataFrame(columns=["timestamp", "price"])
        return df[["timestamp", "close"]].rename(columns={"close": "price"})
