"""Data fetching via yfinance."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import pandas as pd
import yfinance as yf

# SPDR sector ETF mapping
SECTOR_ETF_MAP = {
    "Technology": "XLK",
    "Consumer Cyclical": "XLY",
    "Financial Services": "XLF",
    "Healthcare": "XLV",
    "Industrials": "XLI",
    "Energy": "XLE",
    "Basic Materials": "XLB",
    "Consumer Defensive": "XLP",
    "Utilities": "XLU",
    "Real Estate": "XLRE",
    "Communication Services": "XLC",
}

# Hardcoded fallbacks: ticker -> comparison ETF.
# Single-stock holdings map to their SPDR sector ETF. ETFs and funds (thematic,
# broad-index, commodity, crypto) map to SPY since a sector ETF is not meaningful.
TICKER_SECTOR_FALLBACK = {
    # Sample defaults
    "MSFT": "XLK",
    "AMZN": "XLY",
    # Technology / Semiconductors
    "AMD": "XLK",
    "AVGO": "XLK",
    "STM": "XLK",
    "MU": "XLK",
    "IBM": "XLK",
    "ORCL": "XLK",
    "NOW": "XLK",
    "TEAM": "XLK",
    "IONQ": "XLK",
    "RGTI": "XLK",
    # Healthcare
    "MRNA": "XLV",
    "UNH": "XLV",
    # Industrials
    "CARR": "XLI",
    "JCI": "XLI",
    # Financials
    "KKR": "XLF",
    # Consumer Cyclical
    "TM": "XLY",
    "BABA": "XLY",
    "JD": "XLY",
    "NIO": "XLY",
    # Communication Services
    "BIDU": "XLC",
    # ETFs / funds / commodity / crypto proxies -> broad market
    "QTUM": "SPY",
    "FXAIX": "SPY",
    "FSELX": "XLK",
    "LIT": "SPY",
    "URNM": "SPY",
    "IREN": "XLK",
    "IBIT": "SPY",
    "IAUM": "SPY",
    "NUKZ": "SPY",
}

BENCHMARK_SYMBOLS = ["SPY", "QQQ", "^VIX"]
DEFAULT_TICKERS = ["MSFT", "AMZN", "AMD"]
MIN_TRADING_DAYS = 200  # need at least 200 for 200DMA


@dataclass
class MarketData:
    """Container for all fetched market data."""

    prices: dict[str, pd.DataFrame] = field(default_factory=dict)
    benchmarks: dict[str, pd.DataFrame] = field(default_factory=dict)
    sector_etfs: dict[str, str] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)


def fetch_ohlcv(symbol: str, period: str = "2y") -> Optional[pd.DataFrame]:
    """Fetch daily OHLCV for a single symbol."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, auto_adjust=True)
        if df is None or df.empty:
            return None
        df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        df.index = pd.to_datetime(df.index).tz_localize(None)
        df = df.sort_index()
        # Drop rows with no close (yfinance can return trailing/partial NaN rows)
        df = df.dropna(subset=["Close"])
        # Backfill OHLC from Close for instruments that only report NAV (mutual funds)
        for col in ("Open", "High", "Low"):
            df[col] = df[col].fillna(df["Close"])
        if df.empty:
            return None
        return df
    except Exception as exc:
        return None


def resolve_sector_etf(symbol: str) -> str:
    """Resolve sector ETF for a ticker."""
    if symbol in TICKER_SECTOR_FALLBACK:
        return TICKER_SECTOR_FALLBACK[symbol]
    try:
        info = yf.Ticker(symbol).info
        sector = info.get("sector")
        if sector and sector in SECTOR_ETF_MAP:
            return SECTOR_ETF_MAP[sector]
    except Exception:
        pass
    return "SPY"


def fetch_market_data(tickers: list[str]) -> MarketData:
    """Fetch all required data for VEXD analysis."""
    data = MarketData()
    all_symbols = set(tickers) | set(BENCHMARK_SYMBOLS)

    # Resolve sector ETFs first
    for ticker in tickers:
        sector_etf = resolve_sector_etf(ticker)
        data.sector_etfs[ticker] = sector_etf
        all_symbols.add(sector_etf)

    # Fetch all price data
    for symbol in all_symbols:
        df = fetch_ohlcv(symbol)
        if df is None or len(df) < MIN_TRADING_DAYS:
            if symbol in BENCHMARK_SYMBOLS:
                data.errors[symbol] = f"Insufficient benchmark data for {symbol}"
            elif symbol in tickers:
                data.errors[symbol] = f"Insufficient data for {symbol} ({len(df) if df is not None else 0} days)"
            continue

        if symbol in BENCHMARK_SYMBOLS:
            data.benchmarks[symbol] = df
        else:
            data.prices[symbol] = df

    return data


def get_close_series(df: pd.DataFrame) -> pd.Series:
    """Extract close price series from OHLCV dataframe."""
    return df["Close"].astype(float)
