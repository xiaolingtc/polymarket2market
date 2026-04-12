"""
Visualization helpers for lead-lag analysis results.

All functions return matplotlib Figure objects so callers can show or save them.
"""

from typing import Optional

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

from .correlation import CorrelationAnalyzer, LeadLagResult


def plot_cross_correlation(result: LeadLagResult, figsize=(12, 5)) -> plt.Figure:
    """Bar chart of cross-correlation at each lag.

    Highlights the best lag with a different color.
    """
    fig, ax = plt.subplots(figsize=figsize)
    lags = result.lags
    corrs = result.correlations

    colors = ["#2196F3" if lg != result.best_lag else "#FF5722" for lg in lags]
    ax.bar(lags, corrs, color=colors, width=0.8)
    ax.axhline(0, color="grey", linewidth=0.5)
    ax.axvline(0, color="grey", linewidth=0.5, linestyle="--")

    ax.set_xlabel("Lag (positive = Polymarket leads)")
    ax.set_ylabel("Pearson correlation (returns)")
    ax.set_title(
        f"Cross-Correlation: {result.polymarket_label} vs {result.market_label}\n"
        f"Best lag = {result.best_lag:+d} (r = {result.best_lag_corr:+.3f})"
    )
    fig.tight_layout()
    return fig


def plot_aligned_prices(
    aligned: pd.DataFrame,
    poly_label: str = "Polymarket",
    market_label: str = "Market",
    figsize=(14, 6),
) -> plt.Figure:
    """Dual-axis line chart of the two aligned price series."""
    fig, ax1 = plt.subplots(figsize=figsize)

    color_a = "#1976D2"
    color_b = "#E65100"

    ax1.plot(aligned["timestamp"], aligned["price_a"],
             color=color_a, label=poly_label, linewidth=1.2)
    ax1.set_ylabel(poly_label, color=color_a)
    ax1.tick_params(axis="y", labelcolor=color_a)

    ax2 = ax1.twinx()
    ax2.plot(aligned["timestamp"], aligned["price_b"],
             color=color_b, label=market_label, linewidth=1.2)
    ax2.set_ylabel(market_label, color=color_b)
    ax2.tick_params(axis="y", labelcolor=color_b)

    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()

    ax1.set_title(f"{poly_label} vs {market_label} — Aligned Prices")
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left")

    fig.tight_layout()
    return fig


def plot_rolling_correlation(
    aligned: pd.DataFrame,
    window: int = 24,
    figsize=(14, 4),
) -> plt.Figure:
    """Rolling correlation over time."""
    rc = CorrelationAnalyzer.rolling_correlation(aligned, window=window)

    fig, ax = plt.subplots(figsize=figsize)
    ax.plot(rc["timestamp"], rc["rolling_corr"], color="#7B1FA2", linewidth=1)
    ax.axhline(0, color="grey", linewidth=0.5)
    ax.fill_between(rc["timestamp"], rc["rolling_corr"], alpha=0.15, color="#7B1FA2")

    ax.set_ylabel("Rolling correlation")
    ax.set_xlabel("Time")
    ax.set_title(f"Rolling {window}-period Correlation (returns)")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig


def plot_granger_pvalues(result: LeadLagResult, figsize=(10, 5)) -> plt.Figure:
    """Plot Granger causality p-values for both directions."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=figsize, sharey=True)

    def _plot(ax, gc: Optional[dict], title: str):
        if not gc:
            ax.text(0.5, 0.5, "No data", ha="center", va="center",
                    transform=ax.transAxes)
            ax.set_title(title)
            return
        lags = sorted(gc.keys())
        pvals = [gc[l]["p_value"] for l in lags]
        colors = ["#4CAF50" if p < 0.05 else "#BDBDBD" for p in pvals]
        ax.bar(lags, pvals, color=colors)
        ax.axhline(0.05, color="red", linestyle="--", linewidth=0.8, label="p=0.05")
        ax.set_xlabel("Lag")
        ax.set_ylabel("p-value")
        ax.set_title(title)
        ax.legend(fontsize=8)

    _plot(ax1, result.granger_poly_leads, "Polymarket → Market")
    _plot(ax2, result.granger_market_leads, "Market → Polymarket")

    fig.suptitle(
        f"Granger Causality: {result.polymarket_label} <-> {result.market_label}",
        fontsize=12,
    )
    fig.tight_layout()
    return fig


def save_all_plots(
    result: LeadLagResult,
    aligned: pd.DataFrame,
    output_dir: str = "output",
    prefix: str = "",
) -> list[str]:
    """Generate and save all standard plots. Returns list of saved file paths."""
    import os
    os.makedirs(output_dir, exist_ok=True)

    saved: list[str] = []
    tag = prefix or f"{result.polymarket_label}_vs_{result.market_label}"
    tag = tag.replace(" ", "_").replace("/", "_")

    for name, fig in [
        ("cross_correlation", plot_cross_correlation(result)),
        ("aligned_prices", plot_aligned_prices(
            aligned, result.polymarket_label, result.market_label)),
        ("rolling_correlation", plot_rolling_correlation(aligned)),
        ("granger_pvalues", plot_granger_pvalues(result)),
    ]:
        path = os.path.join(output_dir, f"{tag}_{name}.png")
        fig.savefig(path, dpi=150)
        plt.close(fig)
        saved.append(path)

    return saved
