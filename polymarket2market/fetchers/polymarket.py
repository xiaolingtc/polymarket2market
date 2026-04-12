"""
Fetch market data from Polymarket's public APIs.

Uses two endpoints:
- Gamma API: search and list markets (events, conditions)
- CLOB API: get order book snapshots and price history for specific tokens
"""

import time
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
import requests

from ..config import POLYMARKET_CLOB_API, POLYMARKET_GAMMA_API


class PolymarketFetcher:
    """Fetches prediction market data from Polymarket."""

    def __init__(self, clob_url: str = POLYMARKET_CLOB_API,
                 gamma_url: str = POLYMARKET_GAMMA_API):
        self.clob_url = clob_url.rstrip("/")
        self.gamma_url = gamma_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})

    # ------------------------------------------------------------------
    # Market discovery
    # ------------------------------------------------------------------

    def search_markets(self, query: str, limit: int = 20,
                       active: bool = True) -> list[dict]:
        """Search Polymarket events/markets by keyword.

        Returns a list of market dicts from the Gamma API.
        """
        params = {"limit": limit, "active": str(active).lower()}
        if query:
            params["tag"] = query

        resp = self.session.get(
            f"{self.gamma_url}/markets", params=params
        )
        resp.raise_for_status()
        return resp.json()

    def search_events(self, query: str, limit: int = 20) -> list[dict]:
        """Search Polymarket events by keyword via Gamma API."""
        params = {"limit": limit, "title": query}
        resp = self.session.get(
            f"{self.gamma_url}/events", params=params
        )
        resp.raise_for_status()
        return resp.json()

    def get_market(self, condition_id: str) -> dict:
        """Get a single market's details by condition_id."""
        resp = self.session.get(
            f"{self.clob_url}/markets/{condition_id}"
        )
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Price history
    # ------------------------------------------------------------------

    def get_price_history(
        self,
        token_id: str,
        interval: str = "1h",
        fidelity: int = 60,
        start_ts: Optional[int] = None,
        end_ts: Optional[int] = None,
    ) -> pd.DataFrame:
        """Get CLOB price history for a token (Yes or No outcome).

        Parameters
        ----------
        token_id : str
            The CLOB token ID (from the market's tokens list).
        interval : str
            One of: "1m", "5m", "1h", "1d".
        fidelity : int
            Number of data points to return per request.
        start_ts / end_ts : int, optional
            Unix timestamps to bound the query.

        Returns
        -------
        pd.DataFrame with columns: timestamp, price
        """
        params: dict = {"market": token_id, "interval": interval,
                        "fidelity": fidelity}
        if start_ts:
            params["startTs"] = start_ts
        if end_ts:
            params["endTs"] = end_ts

        resp = self.session.get(
            f"{self.clob_url}/prices-history", params=params
        )
        resp.raise_for_status()
        data = resp.json()

        if not data or "history" not in data:
            return pd.DataFrame(columns=["timestamp", "price"])

        rows = data["history"]
        df = pd.DataFrame(rows)
        if df.empty:
            return pd.DataFrame(columns=["timestamp", "price"])

        # Normalise column names — the API returns {"t": ..., "p": ...}
        if "t" in df.columns:
            df = df.rename(columns={"t": "timestamp", "p": "price"})

        df["timestamp"] = pd.to_numeric(df["timestamp"], errors="coerce")
        df["price"] = pd.to_numeric(df["price"], errors="coerce")
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
        df = df.sort_values("timestamp").reset_index(drop=True)
        return df

    def get_full_price_history(
        self,
        token_id: str,
        start_ts: int,
        end_ts: Optional[int] = None,
        interval: str = "1h",
        fidelity: int = 500,
        rate_limit_sleep: float = 0.3,
    ) -> pd.DataFrame:
        """Page through the price-history endpoint to fetch a larger range.

        Automatically pages forward from *start_ts* to *end_ts* (default: now).
        """
        if end_ts is None:
            end_ts = int(datetime.now(timezone.utc).timestamp())

        all_frames: list[pd.DataFrame] = []
        cursor = start_ts

        while cursor < end_ts:
            chunk = self.get_price_history(
                token_id,
                interval=interval,
                fidelity=fidelity,
                start_ts=cursor,
                end_ts=end_ts,
            )
            if chunk.empty:
                break

            all_frames.append(chunk)
            # Move cursor past the last timestamp we received
            last_ts = int(chunk["timestamp"].iloc[-1].timestamp())
            if last_ts <= cursor:
                break
            cursor = last_ts + 1
            time.sleep(rate_limit_sleep)

        if not all_frames:
            return pd.DataFrame(columns=["timestamp", "price"])

        combined = pd.concat(all_frames, ignore_index=True)
        combined = combined.drop_duplicates(subset="timestamp").sort_values(
            "timestamp"
        ).reset_index(drop=True)
        return combined

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def find_markets_by_keywords(self, keywords: list[str],
                                 limit: int = 50) -> list[dict]:
        """Search for markets matching *any* of the given keywords."""
        seen_ids: set[str] = set()
        results: list[dict] = []
        for kw in keywords:
            for market in self.search_markets(kw, limit=limit):
                mid = market.get("conditionId") or market.get("id", "")
                if mid and mid not in seen_ids:
                    seen_ids.add(mid)
                    results.append(market)
            time.sleep(0.2)
        return results

    def extract_token_ids(self, market: dict) -> dict[str, str]:
        """Extract Yes/No token IDs from a market dict.

        Returns {"yes": token_id, "no": token_id} when available.
        """
        tokens = {}
        clob_ids = market.get("clobTokenIds")
        outcomes = market.get("outcomes")

        if clob_ids and outcomes:
            if isinstance(clob_ids, str):
                import json
                clob_ids = json.loads(clob_ids)
            if isinstance(outcomes, str):
                import json
                outcomes = json.loads(outcomes)
            for outcome, tid in zip(outcomes, clob_ids):
                tokens[outcome.lower()] = tid
        return tokens
