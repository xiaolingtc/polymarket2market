"""
Fetch cryptocurrency price data via the CoinGecko public API.
"""

import time
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
import requests

from ..config import COINGECKO_API


class CryptoFetcher:
    """Fetches crypto OHLC / price data from CoinGecko."""

    def __init__(self, base_url: str = COINGECKO_API):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})

    def get_market_chart(
        self,
        coin_id: str,
        vs_currency: str = "usd",
        days: int = 30,
    ) -> pd.DataFrame:
        """Get price, market_cap, and volume from /coins/{id}/market_chart.

        Parameters
        ----------
        coin_id : str
            CoinGecko ID, e.g. "bitcoin", "ethereum".
        vs_currency : str
            Quote currency.
        days : int
            Number of days of data.  CoinGecko auto-selects granularity:
            1 day  -> 5-min, 2-90 days -> hourly, >90 days -> daily.

        Returns
        -------
        pd.DataFrame with columns: timestamp, price, market_cap, volume
        """
        params = {"vs_currency": vs_currency, "days": days}
        resp = self.session.get(
            f"{self.base_url}/coins/{coin_id}/market_chart", params=params
        )
        resp.raise_for_status()
        data = resp.json()

        prices = data.get("prices", [])
        if not prices:
            return pd.DataFrame(
                columns=["timestamp", "price", "market_cap", "volume"]
            )

        df_price = pd.DataFrame(prices, columns=["ts", "price"])
        df_mcap = pd.DataFrame(
            data.get("market_caps", []), columns=["ts", "market_cap"]
        )
        df_vol = pd.DataFrame(
            data.get("total_volumes", []), columns=["ts", "volume"]
        )

        df = df_price.merge(df_mcap, on="ts", how="left").merge(
            df_vol, on="ts", how="left"
        )
        df["timestamp"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
        df = df.drop(columns=["ts"])
        df = df.sort_values("timestamp").reset_index(drop=True)
        return df

    def get_price_history_range(
        self,
        coin_id: str,
        start: datetime,
        end: Optional[datetime] = None,
        vs_currency: str = "usd",
    ) -> pd.DataFrame:
        """Get granular price data for an arbitrary date range.

        Uses /coins/{id}/market_chart/range.
        """
        if end is None:
            end = datetime.now(timezone.utc)
        start_ts = int(start.timestamp())
        end_ts = int(end.timestamp())

        params = {
            "vs_currency": vs_currency,
            "from": start_ts,
            "to": end_ts,
        }
        resp = self.session.get(
            f"{self.base_url}/coins/{coin_id}/market_chart/range",
            params=params,
        )
        resp.raise_for_status()
        data = resp.json()

        prices = data.get("prices", [])
        if not prices:
            return pd.DataFrame(columns=["timestamp", "price"])

        df = pd.DataFrame(prices, columns=["ts", "price"])
        df["timestamp"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
        df = df.drop(columns=["ts"]).sort_values("timestamp").reset_index(drop=True)
        return df

    def get_close_series(
        self,
        coin_id: str,
        days: int = 30,
        vs_currency: str = "usd",
    ) -> pd.DataFrame:
        """Convenience: return timestamp + price only."""
        df = self.get_market_chart(coin_id, vs_currency, days)
        if df.empty:
            return pd.DataFrame(columns=["timestamp", "price"])
        return df[["timestamp", "price"]]
