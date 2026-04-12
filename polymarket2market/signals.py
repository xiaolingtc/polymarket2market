"""
Signal detection: translates raw correlation analysis into actionable signals.

A "signal" means: we detected that one series is currently leading the other
with statistical significance, and the leader just moved — implying the
follower is likely to move in a predictable direction soon.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import numpy as np
import pandas as pd

from .analysis.correlation import CorrelationAnalyzer, LeadLagResult
from .discovery import MarketPair


class SignalDirection(Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class LeadSide(Enum):
    POLYMARKET_LEADS = "polymarket_leads"
    MARKET_LEADS = "market_leads"
    NO_LEAD = "no_lead"


@dataclass
class Signal:
    """A single actionable signal from the analysis."""

    timestamp: datetime
    pair: MarketPair
    lead_side: LeadSide
    direction: SignalDirection
    strength: str  # "strong", "moderate", "weak"

    # Quantitative details
    best_lag: int
    best_lag_corr: float
    zero_lag_corr: float
    granger_significant: bool
    granger_best_p: float

    # Recent price moves
    poly_recent_return: float = 0.0  # Last-period return of Polymarket
    market_recent_return: float = 0.0  # Last-period return of market asset

    # What the signal implies
    implication: str = ""

    def __str__(self):
        arrow = {"bullish": "▲", "bearish": "▼", "neutral": "─"}[self.direction.value]
        return (
            f"[{self.strength.upper():>8}] {arrow} {self.pair.asset_label:>20} | "
            f"lag={self.best_lag:+d}h r={self.best_lag_corr:+.3f} "
            f"granger={'YES' if self.granger_significant else 'no ':>3} "
            f"| {self.implication}"
        )


class SignalDetector:
    """Detects actionable signals from LeadLagResult + recent price data."""

    def __init__(
        self,
        min_abs_corr: float = 0.15,
        significance_level: float = 0.05,
        min_lag: int = 1,
    ):
        self.min_abs_corr = min_abs_corr
        self.significance_level = significance_level
        self.min_lag = min_lag

    def detect(
        self,
        result: LeadLagResult,
        pair: MarketPair,
        aligned: pd.DataFrame,
    ) -> Optional[Signal]:
        """Analyse a single LeadLagResult and produce a Signal if warranted.

        Returns None if no actionable signal is found.
        """
        if not result.lags or len(aligned) < 20:
            return None

        # ── Determine lead side ──────────────────────────────────────
        best_lag = result.best_lag
        best_corr = result.best_lag_corr

        if abs(best_corr) < self.min_abs_corr:
            return None  # Correlation too weak

        if abs(best_lag) < self.min_lag:
            return None  # No meaningful lead

        if best_lag > 0:
            lead_side = LeadSide.POLYMARKET_LEADS
        elif best_lag < 0:
            lead_side = LeadSide.MARKET_LEADS
        else:
            lead_side = LeadSide.NO_LEAD

        # ── Granger significance ─────────────────────────────────────
        granger_significant = False
        granger_best_p = 1.0

        if lead_side == LeadSide.POLYMARKET_LEADS and result.granger_poly_leads:
            for lag_info in result.granger_poly_leads.values():
                if lag_info["p_value"] < granger_best_p:
                    granger_best_p = lag_info["p_value"]
            granger_significant = granger_best_p < self.significance_level

        elif lead_side == LeadSide.MARKET_LEADS and result.granger_market_leads:
            for lag_info in result.granger_market_leads.values():
                if lag_info["p_value"] < granger_best_p:
                    granger_best_p = lag_info["p_value"]
            granger_significant = granger_best_p < self.significance_level

        # ── Signal strength ──────────────────────────────────────────
        strength = self._classify_strength(best_corr, granger_significant)

        # ── Recent returns (last 3 periods) ──────────────────────────
        poly_returns = aligned["price_a"].pct_change().dropna()
        mkt_returns = aligned["price_b"].pct_change().dropna()

        n_recent = min(3, len(poly_returns))
        poly_recent = float(poly_returns.iloc[-n_recent:].sum()) if n_recent > 0 else 0.0
        mkt_recent = float(mkt_returns.iloc[-n_recent:].sum()) if n_recent > 0 else 0.0

        # ── Direction & implication ──────────────────────────────────
        direction, implication = self._derive_direction(
            lead_side, best_corr, poly_recent, mkt_recent, pair
        )

        return Signal(
            timestamp=datetime.now(timezone.utc),
            pair=pair,
            lead_side=lead_side,
            direction=direction,
            strength=strength,
            best_lag=best_lag,
            best_lag_corr=best_corr,
            zero_lag_corr=result.zero_lag_corr,
            granger_significant=granger_significant,
            granger_best_p=granger_best_p,
            poly_recent_return=poly_recent,
            market_recent_return=mkt_recent,
            implication=implication,
        )

    @staticmethod
    def _classify_strength(corr: float, granger_sig: bool) -> str:
        abs_corr = abs(corr)
        if abs_corr >= 0.4 and granger_sig:
            return "strong"
        if abs_corr >= 0.25 or granger_sig:
            return "moderate"
        return "weak"

    @staticmethod
    def _derive_direction(
        lead_side: LeadSide,
        corr: float,
        poly_ret: float,
        mkt_ret: float,
        pair: MarketPair,
    ) -> tuple[SignalDirection, str]:
        """Determine signal direction and human-readable implication."""

        if lead_side == LeadSide.POLYMARKET_LEADS:
            # Polymarket moved first — market should follow
            leader_ret = poly_ret
            positive_corr = corr > 0

            if abs(leader_ret) < 0.005:
                return SignalDirection.NEUTRAL, (
                    f"Polymarket leads by signal but no recent move. Watch for breakout."
                )

            if (leader_ret > 0 and positive_corr) or (leader_ret < 0 and not positive_corr):
                direction = SignalDirection.BULLISH
                return direction, (
                    f"Polymarket ↑{leader_ret:+.1%} → expect {pair.asset_label} to follow UP "
                    f"(lag ~{abs(pair.poly_current_price)}h, r={corr:+.2f})"
                )
            else:
                direction = SignalDirection.BEARISH
                return direction, (
                    f"Polymarket ↓{leader_ret:+.1%} → expect {pair.asset_label} to follow DOWN "
                    f"(lag ~{abs(pair.poly_current_price)}h, r={corr:+.2f})"
                )

        elif lead_side == LeadSide.MARKET_LEADS:
            # Market moved first — Polymarket should follow (less directly tradeable
            # but useful for understanding information flow)
            leader_ret = mkt_ret

            if abs(leader_ret) < 0.005:
                return SignalDirection.NEUTRAL, (
                    f"{pair.asset_label} leads Polymarket but no recent move."
                )

            if leader_ret > 0:
                return SignalDirection.BULLISH, (
                    f"{pair.asset_label} ↑{leader_ret:+.1%} → "
                    f"Polymarket '{pair.poly_question[:60]}' likely to adjust UP"
                )
            else:
                return SignalDirection.BEARISH, (
                    f"{pair.asset_label} ↓{leader_ret:+.1%} → "
                    f"Polymarket '{pair.poly_question[:60]}' likely to adjust DOWN"
                )

        return SignalDirection.NEUTRAL, "No clear lead-lag detected."
