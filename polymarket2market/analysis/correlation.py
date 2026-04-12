"""
Lead-lag and correlation analysis between Polymarket prices and market prices.

Key methods
-----------
- cross_correlation : compute Pearson correlation at multiple time lags
- granger_causality : test whether one series Granger-causes the other
- rolling_correlation : windowed Pearson correlation over time
- summarise : human-readable summary of the relationship
"""

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.stattools import grangercausalitytests


@dataclass
class LeadLagResult:
    """Container for a single lead-lag analysis result."""

    polymarket_label: str
    market_label: str
    best_lag: int  # positive = polymarket leads, negative = market leads
    best_lag_corr: float
    zero_lag_corr: float
    lags: list[int]
    correlations: list[float]
    granger_poly_leads: Optional[dict] = None  # lag -> (F-stat, p-value)
    granger_market_leads: Optional[dict] = None


class CorrelationAnalyzer:
    """Analyses lead-lag relationships between time series."""

    @staticmethod
    def align_series(
        series_a: pd.DataFrame,
        series_b: pd.DataFrame,
        resample: str = "1h",
        price_col: str = "price",
    ) -> pd.DataFrame:
        """Resample two (timestamp, price) DataFrames and inner-join them.

        Returns a DataFrame with columns: timestamp, price_a, price_b.
        Both series are forward-filled after resampling.
        """
        def _resample(df: pd.DataFrame, label: str) -> pd.DataFrame:
            tmp = df[["timestamp", price_col]].copy()
            tmp = tmp.set_index("timestamp").sort_index()
            tmp = tmp.resample(resample).last().ffill().dropna()
            tmp = tmp.rename(columns={price_col: label})
            return tmp

        a = _resample(series_a, "price_a")
        b = _resample(series_b, "price_b")

        merged = a.join(b, how="inner").dropna()
        merged = merged.reset_index()
        return merged

    @staticmethod
    def cross_correlation(
        aligned: pd.DataFrame,
        max_lag: int = 72,
        use_returns: bool = True,
    ) -> tuple[list[int], list[float]]:
        """Compute Pearson correlation at integer lags from -max_lag to +max_lag.

        A positive lag means series_a (Polymarket) is *shifted forward* — i.e.
        Polymarket values are compared against *later* market values, which
        tests whether Polymarket *leads* the market.

        Parameters
        ----------
        aligned : pd.DataFrame
            Must contain price_a and price_b (output of align_series).
        max_lag : int
            Maximum number of periods (in the resampled resolution) to shift.
        use_returns : bool
            If True, compute correlation on period-over-period returns instead
            of raw prices.  This avoids spurious correlation from trending data.

        Returns
        -------
        (lags, correlations) where lags[i] corresponds to correlations[i].
        """
        a = aligned["price_a"].values.astype(float)
        b = aligned["price_b"].values.astype(float)

        if use_returns:
            a = np.diff(a) / (a[:-1] + 1e-12)
            b = np.diff(b) / (b[:-1] + 1e-12)

        n = len(a)
        lags: list[int] = []
        corrs: list[float] = []

        for lag in range(-max_lag, max_lag + 1):
            if lag >= 0:
                x = a[:n - lag] if lag else a
                y = b[lag:] if lag else b
            else:
                x = a[-lag:]
                y = b[:n + lag]
            if len(x) < 10:
                continue
            r, _ = stats.pearsonr(x, y)
            lags.append(lag)
            corrs.append(r)

        return lags, corrs

    @staticmethod
    def find_best_lag(lags: list[int], corrs: list[float]) -> tuple[int, float]:
        """Return the lag with the highest absolute correlation."""
        abs_corrs = [abs(c) for c in corrs]
        idx = int(np.argmax(abs_corrs))
        return lags[idx], corrs[idx]

    @staticmethod
    def granger_causality(
        aligned: pd.DataFrame,
        max_lag: int = 12,
        use_returns: bool = True,
    ) -> tuple[dict, dict]:
        """Run pairwise Granger causality tests.

        Returns
        -------
        (poly_leads, market_leads)
        Each is a dict: lag -> {"f_stat": float, "p_value": float}.

        poly_leads tests H0: Polymarket does NOT Granger-cause the market.
        market_leads tests H0: The market does NOT Granger-cause Polymarket.
        """
        a = aligned["price_a"].values.astype(float)
        b = aligned["price_b"].values.astype(float)

        if use_returns:
            a = np.diff(a) / (a[:-1] + 1e-12)
            b = np.diff(b) / (b[:-1] + 1e-12)

        df = pd.DataFrame({"poly": a, "market": b}).dropna()

        def _run(data: pd.DataFrame, max_l: int) -> dict:
            results = {}
            try:
                gc = grangercausalitytests(data, maxlag=max_l, verbose=False)
                for lag, res in gc.items():
                    f_test = res[0]["ssr_ftest"]
                    results[lag] = {"f_stat": f_test[0], "p_value": f_test[1]}
            except Exception:
                pass
            return results

        # "Does poly Granger-cause market?" -> column order [market, poly]
        poly_leads = _run(df[["market", "poly"]], max_lag)
        # "Does market Granger-cause poly?" -> column order [poly, market]
        market_leads = _run(df[["poly", "market"]], max_lag)

        return poly_leads, market_leads

    @staticmethod
    def rolling_correlation(
        aligned: pd.DataFrame,
        window: int = 24,
        use_returns: bool = True,
    ) -> pd.DataFrame:
        """Compute rolling Pearson correlation between the two series.

        Returns a DataFrame: timestamp, rolling_corr.
        """
        df = aligned.copy()
        if use_returns:
            df["ret_a"] = df["price_a"].pct_change()
            df["ret_b"] = df["price_b"].pct_change()
            col_a, col_b = "ret_a", "ret_b"
        else:
            col_a, col_b = "price_a", "price_b"

        df["rolling_corr"] = (
            df[col_a].rolling(window).corr(df[col_b])
        )
        return df[["timestamp", "rolling_corr"]].dropna().reset_index(drop=True)

    # ------------------------------------------------------------------
    # High-level wrapper
    # ------------------------------------------------------------------

    def analyse(
        self,
        poly_series: pd.DataFrame,
        market_series: pd.DataFrame,
        poly_label: str = "Polymarket",
        market_label: str = "Market",
        resample: str = "1h",
        max_lag: int = 72,
        granger_max_lag: int = 12,
    ) -> LeadLagResult:
        """Run the full analysis pipeline and return a LeadLagResult."""
        aligned = self.align_series(poly_series, market_series, resample)

        if len(aligned) < 20:
            return LeadLagResult(
                polymarket_label=poly_label,
                market_label=market_label,
                best_lag=0,
                best_lag_corr=0.0,
                zero_lag_corr=0.0,
                lags=[],
                correlations=[],
            )

        lags, corrs = self.cross_correlation(aligned, max_lag=max_lag)
        best_lag, best_corr = self.find_best_lag(lags, corrs)

        zero_idx = lags.index(0) if 0 in lags else None
        zero_corr = corrs[zero_idx] if zero_idx is not None else 0.0

        poly_leads, market_leads = self.granger_causality(
            aligned, max_lag=granger_max_lag
        )

        return LeadLagResult(
            polymarket_label=poly_label,
            market_label=market_label,
            best_lag=best_lag,
            best_lag_corr=best_corr,
            zero_lag_corr=zero_corr,
            lags=lags,
            correlations=corrs,
            granger_poly_leads=poly_leads,
            granger_market_leads=market_leads,
        )

    @staticmethod
    def summarise(result: LeadLagResult, significance: float = 0.05) -> str:
        """Return a human-readable summary of the lead-lag relationship."""
        lines: list[str] = []
        lines.append(
            f"=== {result.polymarket_label}  <->  {result.market_label} ==="
        )
        lines.append(f"Zero-lag correlation (returns): {result.zero_lag_corr:+.4f}")
        lines.append(
            f"Best lag: {result.best_lag:+d} periods  "
            f"(correlation {result.best_lag_corr:+.4f})"
        )

        if result.best_lag > 0:
            lines.append(
                "  -> Polymarket appears to LEAD the market by "
                f"~{abs(result.best_lag)} periods."
            )
        elif result.best_lag < 0:
            lines.append(
                "  -> The market appears to LEAD Polymarket by "
                f"~{abs(result.best_lag)} periods."
            )
        else:
            lines.append("  -> No detectable lead-lag (maximum at lag 0).")

        # Granger causality summary
        def _granger_summary(label: str, gc: Optional[dict]) -> None:
            if not gc:
                lines.append(f"  Granger ({label}): not computed")
                return
            sig_lags = [
                lag for lag, v in gc.items() if v["p_value"] < significance
            ]
            if sig_lags:
                best = min(gc.items(), key=lambda x: x[1]["p_value"])
                lines.append(
                    f"  Granger ({label}): SIGNIFICANT at lags {sig_lags} "
                    f"(best p={best[1]['p_value']:.4e} at lag {best[0]})"
                )
            else:
                lines.append(f"  Granger ({label}): not significant (p>{significance})")

        _granger_summary("Polymarket -> Market", result.granger_poly_leads)
        _granger_summary("Market -> Polymarket", result.granger_market_leads)

        return "\n".join(lines)
