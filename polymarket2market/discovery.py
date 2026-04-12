"""
Automatic discovery of Polymarket <-> financial market pairs.

Scans Polymarket for active markets, uses keyword/pattern matching to
identify which markets relate to tradeable financial assets, and returns
structured pairs ready for correlation analysis.

No manual token ID input required.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Optional

from .fetchers.polymarket import PolymarketFetcher


@dataclass
class MarketPair:
    """A discovered pairing between a Polymarket contract and a financial asset."""

    # Polymarket side
    poly_question: str
    poly_condition_id: str
    poly_token_id: str  # YES outcome token
    poly_token_id_no: str = ""  # NO outcome token (optional)

    # Financial market side
    category: str = ""  # "crypto", "stock", "macro", "forex"
    asset_type: str = ""  # "crypto" or "stock" — used by fetchers
    asset_id: str = ""  # CoinGecko ID or Yahoo ticker
    asset_label: str = ""  # Human-readable label

    # Metadata
    poly_volume: float = 0.0
    poly_current_price: float = 0.0
    match_rule: str = ""  # Which rule matched
    tags: list[str] = field(default_factory=list)


# ──────────────────────────────────────────────────────────────────────
# Matching rules
# ──────────────────────────────────────────────────────────────────────
# Each rule: pattern (applied to question+description), then one or more
# target assets to pair against.

MATCH_RULES: list[dict] = [
    # ── Crypto price targets ──
    {
        "name": "btc_price",
        "patterns": [
            r"bitcoin.{0,30}(price|above|below|reach|hit|end|close)",
            r"btc.{0,30}(price|above|below|reach|hit|\$[\d,]+)",
            r"bitcoin.{0,10}\$[\d,]+",
            r"will bitcoin",
        ],
        "targets": [
            {"asset_type": "crypto", "asset_id": "bitcoin", "label": "BTC/USD"},
            {"asset_type": "stock", "asset_id": "IBIT", "label": "IBIT (BTC ETF)"},
            {"asset_type": "stock", "asset_id": "MSTR", "label": "MSTR (Strategy)"},
            {"asset_type": "stock", "asset_id": "COIN", "label": "COIN (Coinbase)"},
        ],
        "category": "crypto",
    },
    {
        "name": "eth_price",
        "patterns": [
            r"ethereum.{0,30}(price|above|below|reach|hit|end|close)",
            r"eth.{0,30}(price|above|below|reach|hit|\$[\d,]+)",
            r"ethereum.{0,10}\$[\d,]+",
            r"will ethereum",
            r"ether.{0,30}(price|above|below)",
        ],
        "targets": [
            {"asset_type": "crypto", "asset_id": "ethereum", "label": "ETH/USD"},
            {"asset_type": "stock", "asset_id": "ETHA", "label": "ETHA (ETH ETF)"},
        ],
        "category": "crypto",
    },
    {
        "name": "sol_price",
        "patterns": [
            r"solana.{0,30}(price|above|below|reach|hit)",
            r"sol.{0,30}(price|above|below|\$[\d,]+)",
        ],
        "targets": [
            {"asset_type": "crypto", "asset_id": "solana", "label": "SOL/USD"},
        ],
        "category": "crypto",
    },
    {
        "name": "crypto_generic",
        "patterns": [
            r"(crypto|cryptocurrency).{0,30}(market cap|crash|bull|bear)",
            r"(defi|nft).{0,20}(total|market)",
        ],
        "targets": [
            {"asset_type": "crypto", "asset_id": "bitcoin", "label": "BTC/USD"},
            {"asset_type": "crypto", "asset_id": "ethereum", "label": "ETH/USD"},
        ],
        "category": "crypto",
    },
    # ── Fed / Interest rates ──
    {
        "name": "fed_rate",
        "patterns": [
            r"(federal reserve|fed).{0,40}(rate|cut|hike|hold|pause)",
            r"fomc.{0,30}(rate|decision|cut|hike)",
            r"interest rate.{0,30}(cut|hike|hold|lower|raise)",
            r"(rate cut|rate hike)",
        ],
        "targets": [
            {"asset_type": "stock", "asset_id": "SPY", "label": "SPY (S&P 500)"},
            {"asset_type": "stock", "asset_id": "QQQ", "label": "QQQ (Nasdaq)"},
            {"asset_type": "stock", "asset_id": "TLT", "label": "TLT (20Y Treasury)"},
            {"asset_type": "crypto", "asset_id": "bitcoin", "label": "BTC/USD"},
        ],
        "category": "macro",
    },
    # ── Recession / GDP ──
    {
        "name": "recession",
        "patterns": [
            r"recession",
            r"gdp.{0,20}(negative|contract|growth|decline|shrink)",
            r"economic.{0,20}(downturn|crisis|collapse)",
        ],
        "targets": [
            {"asset_type": "stock", "asset_id": "SPY", "label": "SPY (S&P 500)"},
            {"asset_type": "stock", "asset_id": "TLT", "label": "TLT (20Y Treasury)"},
            {"asset_type": "stock", "asset_id": "GLD", "label": "GLD (Gold)"},
            {"asset_type": "crypto", "asset_id": "bitcoin", "label": "BTC/USD"},
        ],
        "category": "macro",
    },
    # ── Inflation / CPI ──
    {
        "name": "inflation",
        "patterns": [
            r"inflation.{0,30}(above|below|rate|cpi|pce)",
            r"cpi.{0,20}(above|below|print|report|higher|lower)",
        ],
        "targets": [
            {"asset_type": "stock", "asset_id": "SPY", "label": "SPY (S&P 500)"},
            {"asset_type": "stock", "asset_id": "TLT", "label": "TLT (20Y Treasury)"},
            {"asset_type": "stock", "asset_id": "GLD", "label": "GLD (Gold)"},
            {"asset_type": "crypto", "asset_id": "bitcoin", "label": "BTC/USD"},
        ],
        "category": "macro",
    },
    # ── Tariffs / Trade ──
    {
        "name": "tariff",
        "patterns": [
            r"tariff",
            r"trade war",
            r"trade.{0,20}(ban|restrict|sanction)",
            r"(china|eu|europe).{0,30}(tariff|trade|sanction)",
        ],
        "targets": [
            {"asset_type": "stock", "asset_id": "SPY", "label": "SPY (S&P 500)"},
            {"asset_type": "stock", "asset_id": "EEM", "label": "EEM (Emerging Mkts)"},
            {"asset_type": "stock", "asset_id": "FXI", "label": "FXI (China)"},
            {"asset_type": "crypto", "asset_id": "bitcoin", "label": "BTC/USD"},
        ],
        "category": "macro",
    },
    # ── Stock market specific ──
    {
        "name": "sp500",
        "patterns": [
            r"s&?p.?500.{0,30}(above|below|reach|hit|close|end)",
            r"stock market.{0,30}(crash|correction|all.time|ath|record)",
            r"(dow|nasdaq|russell).{0,30}(above|below|reach|hit|record)",
        ],
        "targets": [
            {"asset_type": "stock", "asset_id": "SPY", "label": "SPY (S&P 500)"},
            {"asset_type": "stock", "asset_id": "QQQ", "label": "QQQ (Nasdaq)"},
            {"asset_type": "stock", "asset_id": "IWM", "label": "IWM (Russell 2000)"},
        ],
        "category": "stock",
    },
    # ── Tech companies ──
    {
        "name": "tech_stocks",
        "patterns": [
            r"(tesla|tsla).{0,30}(stock|price|above|below|market cap)",
            r"(apple|aapl).{0,30}(stock|price|above|below|market cap)",
            r"(nvidia|nvda).{0,30}(stock|price|above|below|market cap)",
            r"(google|goog|alphabet).{0,30}(stock|price|above|below)",
            r"(microsoft|msft).{0,30}(stock|price|above|below)",
            r"(amazon|amzn).{0,30}(stock|price|above|below)",
            r"(meta|facebook).{0,30}(stock|price|above|below)",
        ],
        "targets": [],  # Filled dynamically from match
        "category": "stock",
        "dynamic_ticker": True,
    },
    # ── Oil / Energy ──
    {
        "name": "oil_energy",
        "patterns": [
            r"oil.{0,30}(price|above|below|barrel|\$)",
            r"(crude|brent|wti).{0,20}(price|above|below)",
            r"opec.{0,20}(cut|production|output)",
        ],
        "targets": [
            {"asset_type": "stock", "asset_id": "USO", "label": "USO (Oil)"},
            {"asset_type": "stock", "asset_id": "XLE", "label": "XLE (Energy)"},
        ],
        "category": "commodity",
    },
    # ── Geopolitical / War ──
    {
        "name": "geopolitical",
        "patterns": [
            r"(war|ceasefire|invasion|conflict).{0,30}(ukraine|russia|israel|iran|gaza|taiwan)",
            r"(ukraine|russia|israel|iran|gaza).{0,30}(war|ceasefire|peace|attack|strike)",
        ],
        "targets": [
            {"asset_type": "stock", "asset_id": "SPY", "label": "SPY (S&P 500)"},
            {"asset_type": "stock", "asset_id": "GLD", "label": "GLD (Gold)"},
            {"asset_type": "stock", "asset_id": "USO", "label": "USO (Oil)"},
            {"asset_type": "crypto", "asset_id": "bitcoin", "label": "BTC/USD"},
        ],
        "category": "geopolitical",
    },
]

# Dynamic ticker resolution for tech_stocks rule
_COMPANY_TICKER_MAP = {
    "tesla": "TSLA", "tsla": "TSLA",
    "apple": "AAPL", "aapl": "AAPL",
    "nvidia": "NVDA", "nvda": "NVDA",
    "google": "GOOGL", "goog": "GOOGL", "alphabet": "GOOGL",
    "microsoft": "MSFT", "msft": "MSFT",
    "amazon": "AMZN", "amzn": "AMZN",
    "meta": "META", "facebook": "META",
}


class MarketDiscovery:
    """Automatically discovers Polymarket <-> financial market pairs."""

    def __init__(self, fetcher: Optional[PolymarketFetcher] = None,
                 min_volume: float = 0.0):
        self.fetcher = fetcher or PolymarketFetcher()
        self.min_volume = min_volume
        self._cache: dict[str, MarketPair] = {}

    # ------------------------------------------------------------------
    # Core scanning
    # ------------------------------------------------------------------

    def scan(self, limit_per_keyword: int = 30) -> list[MarketPair]:
        """Full scan: fetch markets from Polymarket, match against rules.

        Returns a deduplicated list of MarketPair objects.
        """
        # Collect a broad set of search keywords from all rules
        search_keywords = self._build_search_keywords()
        raw_markets = self._fetch_markets(search_keywords, limit_per_keyword)

        pairs: list[MarketPair] = []
        seen: set[str] = set()  # (condition_id, asset_id) dedup key

        for market in raw_markets:
            matched_pairs = self._match_market(market)
            for pair in matched_pairs:
                key = (pair.poly_condition_id, pair.asset_id)
                if key not in seen:
                    seen.add(key)
                    pairs.append(pair)

        # Sort by volume descending — highest-volume pairs first
        pairs.sort(key=lambda p: p.poly_volume, reverse=True)

        # Update cache
        for p in pairs:
            self._cache[f"{p.poly_condition_id}:{p.asset_id}"] = p

        return pairs

    def get_cached_pairs(self) -> list[MarketPair]:
        """Return the most recently discovered pairs from cache."""
        return list(self._cache.values())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_search_keywords(self) -> list[str]:
        """Extract search keywords from match rules for API queries."""
        keywords = set()
        # Core financial terms to search Polymarket with
        base_keywords = [
            "bitcoin", "btc", "ethereum", "eth", "solana", "crypto",
            "fed", "fomc", "interest rate", "rate cut",
            "recession", "gdp", "inflation", "cpi",
            "tariff", "trade",
            "s&p 500", "stock market", "nasdaq",
            "tesla", "apple", "nvidia", "google", "microsoft", "amazon", "meta",
            "oil", "crude", "opec",
            "war", "ceasefire", "ukraine", "israel", "iran",
        ]
        keywords.update(base_keywords)
        return list(keywords)

    def _fetch_markets(self, keywords: list[str],
                       limit_per_keyword: int) -> list[dict]:
        """Fetch markets from Polymarket for all keywords, deduplicated."""
        seen_ids: set[str] = set()
        all_markets: list[dict] = []

        for kw in keywords:
            try:
                markets = self.fetcher.search_markets(kw, limit=limit_per_keyword)
                for m in markets:
                    mid = m.get("conditionId") or m.get("id", "")
                    if mid and mid not in seen_ids:
                        seen_ids.add(mid)
                        all_markets.append(m)
                time.sleep(0.25)  # Rate limiting
            except Exception as e:
                print(f"[discovery] Warning: search for '{kw}' failed: {e}")
                continue

        # Also fetch top markets by volume (catches popular ones we might miss)
        try:
            top_markets = self.fetcher.search_markets("", limit=100)
            for m in top_markets:
                mid = m.get("conditionId") or m.get("id", "")
                if mid and mid not in seen_ids:
                    seen_ids.add(mid)
                    all_markets.append(m)
        except Exception:
            pass

        return all_markets

    def _match_market(self, market: dict) -> list[MarketPair]:
        """Try to match a single Polymarket market against all rules."""
        question = (market.get("question") or market.get("title") or "").lower()
        description = (market.get("description") or "").lower()
        search_text = f"{question} {description}"

        # Extract token IDs
        tokens = self.fetcher.extract_token_ids(market)
        yes_token = tokens.get("yes", tokens.get("Yes", ""))
        no_token = tokens.get("no", tokens.get("No", ""))

        if not yes_token:
            return []

        # Volume filter
        volume = 0.0
        for vol_key in ("volume", "volumeNum", "volume24hr"):
            v = market.get(vol_key)
            if v is not None:
                try:
                    volume = float(v)
                    break
                except (ValueError, TypeError):
                    pass
        if volume < self.min_volume:
            return []

        # Current price
        current_price = 0.0
        prices_str = market.get("outcomePrices")
        if prices_str:
            try:
                import json
                prices = json.loads(prices_str) if isinstance(prices_str, str) else prices_str
                if prices:
                    current_price = float(prices[0])
            except (json.JSONDecodeError, ValueError, IndexError):
                pass

        # Tags
        tag_str = market.get("tags") or ""
        if isinstance(tag_str, str):
            tags = [t.strip() for t in tag_str.split(",") if t.strip()]
        elif isinstance(tag_str, list):
            tags = tag_str
        else:
            tags = []

        # Match against rules
        pairs: list[MarketPair] = []

        for rule in MATCH_RULES:
            matched = False
            for pattern in rule["patterns"]:
                if re.search(pattern, search_text, re.IGNORECASE):
                    matched = True
                    break

            if not matched:
                continue

            targets = rule["targets"]

            # Dynamic ticker resolution (e.g., "Tesla stock price" -> TSLA)
            if rule.get("dynamic_ticker"):
                targets = self._resolve_dynamic_targets(search_text)

            for target in targets:
                pair = MarketPair(
                    poly_question=market.get("question") or market.get("title", "?"),
                    poly_condition_id=market.get("conditionId", ""),
                    poly_token_id=yes_token,
                    poly_token_id_no=no_token,
                    category=rule["category"],
                    asset_type=target["asset_type"],
                    asset_id=target["asset_id"],
                    asset_label=target["label"],
                    poly_volume=volume,
                    poly_current_price=current_price,
                    match_rule=rule["name"],
                    tags=tags,
                )
                pairs.append(pair)

        return pairs

    @staticmethod
    def _resolve_dynamic_targets(text: str) -> list[dict]:
        """Resolve company mentions in text to ticker targets."""
        targets: list[dict] = []
        seen_tickers: set[str] = set()
        for keyword, ticker in _COMPANY_TICKER_MAP.items():
            if keyword in text and ticker not in seen_tickers:
                seen_tickers.add(ticker)
                targets.append({
                    "asset_type": "stock",
                    "asset_id": ticker,
                    "label": f"{ticker}",
                })
        return targets
