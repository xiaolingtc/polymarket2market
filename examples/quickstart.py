#!/usr/bin/env python3
"""
Quick-start example: step-by-step lead-lag analysis.

This script demonstrates the full workflow:
1. Discover relevant Polymarket markets
2. Fetch Polymarket + financial market data
3. Run cross-correlation and Granger causality analysis
4. Generate visualizations
"""

from datetime import datetime, timedelta, timezone

from polymarket2market.fetchers import PolymarketFetcher, StockFetcher, CryptoFetcher
from polymarket2market.analysis.correlation import CorrelationAnalyzer
from polymarket2market.analysis.visualize import (
    plot_cross_correlation,
    plot_aligned_prices,
    plot_rolling_correlation,
    plot_granger_pvalues,
)

# ── Step 1: Discover Polymarket markets ─────────────────────────────

print("Step 1: Searching for Bitcoin-related Polymarket markets...")
poly = PolymarketFetcher()
markets = poly.find_markets_by_keywords(["bitcoin", "btc"], limit=10)

for m in markets[:5]:
    question = m.get("question", m.get("title", "N/A"))
    tokens = poly.extract_token_ids(m)
    print(f"  • {question}")
    for outcome, tid in tokens.items():
        print(f"    {outcome}: {tid}")

if not markets:
    print("  No markets found. Try different keywords.")
    exit(0)

# Pick the first market's YES token for demonstration
first_market = markets[0]
tokens = poly.extract_token_ids(first_market)
token_id = tokens.get("yes") or tokens.get("Yes")
if not token_id:
    print("  Could not extract a YES token ID. Exiting.")
    exit(1)

print(f"\nUsing market: {first_market.get('question', '?')}")
print(f"Token ID (Yes): {token_id}\n")

# ── Step 2: Fetch price data ────────────────────────────────────────

print("Step 2: Fetching price data (last 30 days)...")

days = 30
start_ts = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())

# Polymarket price history
poly_prices = poly.get_full_price_history(token_id, start_ts=start_ts)
print(f"  Polymarket: {len(poly_prices)} data points")

# Bitcoin (crypto) via CoinGecko
crypto = CryptoFetcher()
btc_prices = crypto.get_close_series("bitcoin", days=days)
print(f"  Bitcoin (CoinGecko): {len(btc_prices)} data points")

# Bitcoin ETF (stock) via yfinance
stock = StockFetcher()
ibit_prices = stock.get_close_series("IBIT", start=(datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d"))
print(f"  IBIT ETF (yfinance): {len(ibit_prices)} data points\n")

# ── Step 3: Run analysis ───────────────────────────────────────────

print("Step 3: Running correlation analysis...")
analyzer = CorrelationAnalyzer()

# vs Bitcoin spot price
if not poly_prices.empty and not btc_prices.empty:
    result_btc = analyzer.analyse(
        poly_prices, btc_prices,
        poly_label="Polymarket (BTC market)",
        market_label="Bitcoin (spot)",
        max_lag=72,
    )
    print("\n" + analyzer.summarise(result_btc))

# vs IBIT ETF
if not poly_prices.empty and not ibit_prices.empty:
    result_ibit = analyzer.analyse(
        poly_prices, ibit_prices,
        poly_label="Polymarket (BTC market)",
        market_label="IBIT (Bitcoin ETF)",
        max_lag=48,
    )
    print("\n" + analyzer.summarise(result_ibit))

# ── Step 4: Visualize ──────────────────────────────────────────────

print("\nStep 4: Generating plots...")

import os
os.makedirs("output/quickstart", exist_ok=True)

if not poly_prices.empty and not btc_prices.empty:
    aligned = analyzer.align_series(poly_prices, btc_prices)

    fig1 = plot_aligned_prices(aligned, "Polymarket (BTC)", "Bitcoin")
    fig1.savefig("output/quickstart/btc_aligned.png", dpi=150)

    fig2 = plot_cross_correlation(result_btc)
    fig2.savefig("output/quickstart/btc_xcorr.png", dpi=150)

    fig3 = plot_rolling_correlation(aligned)
    fig3.savefig("output/quickstart/btc_rolling.png", dpi=150)

    fig4 = plot_granger_pvalues(result_btc)
    fig4.savefig("output/quickstart/btc_granger.png", dpi=150)

    print("  Saved 4 plots to output/quickstart/")

print("\nDone! Check the output/ directory for plots.")
