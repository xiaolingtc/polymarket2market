"""
Default configuration for data sources and analysis parameters.
"""

# Polymarket CLOB API (public, no key required for market data)
POLYMARKET_CLOB_API = "https://clob.polymarket.com"
POLYMARKET_GAMMA_API = "https://gamma-api.polymarket.com"

# CoinGecko public API
COINGECKO_API = "https://api.coingecko.com/api/v3"

# Default analysis parameters
DEFAULT_MAX_LAG_HOURS = 72
DEFAULT_SIGNIFICANCE_LEVEL = 0.05
DEFAULT_RESAMPLE_INTERVAL = "1h"

# Well-known Polymarket <-> Market mappings
# Each entry: polymarket slug/keyword -> corresponding ticker(s)
KNOWN_MARKET_PAIRS = {
    # Crypto price markets
    "bitcoin": {
        "keywords": ["bitcoin", "btc"],
        "crypto_tickers": ["bitcoin"],
        "stock_tickers": ["IBIT", "MSTR", "COIN"],
    },
    "ethereum": {
        "keywords": ["ethereum", "eth"],
        "crypto_tickers": ["ethereum"],
        "stock_tickers": ["ETHA"],
    },
    # Fed / macro markets
    "fed-rate": {
        "keywords": ["federal reserve", "fed", "interest rate", "fomc"],
        "crypto_tickers": ["bitcoin"],
        "stock_tickers": ["SPY", "QQQ", "TLT"],
    },
    "recession": {
        "keywords": ["recession", "gdp"],
        "crypto_tickers": ["bitcoin"],
        "stock_tickers": ["SPY", "VIX"],
    },
    # Trump / policy-related
    "trump-tariff": {
        "keywords": ["tariff", "trade war"],
        "crypto_tickers": ["bitcoin"],
        "stock_tickers": ["SPY", "EEM", "FXI"],
    },
}
