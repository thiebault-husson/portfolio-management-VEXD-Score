"""Metric calculations for VEXD framework."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

TRADING_DAYS = {
    "1m": 21,
    "3m": 63,
    "6m": 126,
    "12m": 252,
}


@dataclass
class TrendMetrics:
    current_price: float
    sma_20: float
    sma_50: float
    sma_100: float
    sma_200: float
    dist_50dma_pct: float
    dist_100dma_pct: float
    dist_200dma_pct: float
    sma_200_slope_pct: float
    price_above_50dma: bool
    price_above_200dma: bool
    sma_50_above_200dma: bool
    trend_state: str


@dataclass
class DrawdownMetrics:
    dd_1m_pct: float
    dd_3m_pct: float
    dd_6m_pct: float
    dd_12m_pct: float
    max_dd_12m_pct: float
    days_since_peak: int
    drawdown_velocity: float
    new_lows: bool
    max_dd_worsening: bool


@dataclass
class VolatilityMetrics:
    realized_vol_20d: float
    realized_vol_60d: float
    atr_pct: float
    atr_percentile: float
    vol_percentile: float
    vol_regime: str


@dataclass
class RelativeStrengthMetrics:
    return_1m: float
    return_3m: float
    return_6m: float
    return_12m: float
    excess_spy_1m: float
    excess_spy_3m: float
    excess_spy_6m: float
    excess_spy_12m: float
    excess_sector_3m: float
    excess_sector_6m: float
    rs_percentile: float


@dataclass
class TickerMetrics:
    ticker: str
    trend: TrendMetrics
    drawdown: DrawdownMetrics
    volatility: VolatilityMetrics
    relative_strength: RelativeStrengthMetrics
    data_days: int
    data_sufficient: bool


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window=window, min_periods=window).mean()


def compute_trend_metrics(close: pd.Series) -> TrendMetrics:
    """Compute trend-related metrics."""
    current = float(close.iloc[-1])
    s20 = float(sma(close, 20).iloc[-1])
    s50 = float(sma(close, 50).iloc[-1])
    s100 = float(sma(close, 100).iloc[-1])
    s200 = float(sma(close, 200).iloc[-1])

    dist_50 = (current / s50 - 1) * 100 if s50 else 0.0
    dist_100 = (current / s100 - 1) * 100 if s100 else 0.0
    dist_200 = (current / s200 - 1) * 100 if s200 else 0.0

    sma200_series = sma(close, 200)
    if len(sma200_series.dropna()) >= 21:
        slope = (sma200_series.iloc[-1] / sma200_series.iloc[-21] - 1) * 100
    else:
        slope = 0.0

    above_50 = current > s50
    above_200 = current > s200
    ma50_above_200 = s50 > s200

    trend_state = _classify_trend_state(
        above_50, above_200, ma50_above_200, slope, dist_200
    )

    return TrendMetrics(
        current_price=current,
        sma_20=s20,
        sma_50=s50,
        sma_100=s100,
        sma_200=s200,
        dist_50dma_pct=dist_50,
        dist_100dma_pct=dist_100,
        dist_200dma_pct=dist_200,
        sma_200_slope_pct=slope,
        price_above_50dma=above_50,
        price_above_200dma=above_200,
        sma_50_above_200dma=ma50_above_200,
        trend_state=trend_state,
    )


def _classify_trend_state(
    above_50: bool,
    above_200: bool,
    ma50_above_200: bool,
    slope: float,
    dist_200: float,
) -> str:
    """Classify trend state per VEXD spec."""
    if above_50 and above_200 and ma50_above_200 and slope > 0.5 and dist_200 > 5:
        return "Strong Uptrend"
    if above_50 and above_200 and ma50_above_200 and slope >= 0:
        return "Uptrend"
    if above_200 and ma50_above_200:
        return "Neutral"
    if not above_50 and above_200:
        return "Weakening"
    if not above_200 and not above_50 and slope < 0:
        return "Downtrend"
    if not above_200 and dist_200 < -10:
        return "Severe Downtrend"
    if not above_200:
        return "Downtrend"
    return "Neutral"


def compute_drawdown(close: pd.Series, window: int) -> float:
    """Drawdown from N-day high as percentage."""
    if len(close) < window:
        window = len(close)
    segment = close.iloc[-window:]
    peak = segment.max()
    current = segment.iloc[-1]
    return (current / peak - 1) * 100 if peak else 0.0


def compute_drawdown_metrics(close: pd.Series) -> DrawdownMetrics:
    """Compute drawdown-related metrics."""
    dd_1m = compute_drawdown(close, TRADING_DAYS["1m"])
    dd_3m = compute_drawdown(close, TRADING_DAYS["3m"])
    dd_6m = compute_drawdown(close, TRADING_DAYS["6m"])
    dd_12m = compute_drawdown(close, TRADING_DAYS["12m"])

    lookback = min(len(close), TRADING_DAYS["12m"])
    segment = close.iloc[-lookback:]
    running_max = segment.cummax()
    drawdowns = segment / running_max - 1
    max_dd = float(drawdowns.min() * 100)

    peak_idx = segment.idxmax()
    days_since_peak = len(segment) - segment.index.get_loc(peak_idx) - 1

    # Drawdown velocity: change in 3M drawdown over last 10 days
    if len(close) >= TRADING_DAYS["3m"] + 10:
        dd_now = compute_drawdown(close, TRADING_DAYS["3m"])
        dd_prior = compute_drawdown(close.iloc[:-10], TRADING_DAYS["3m"])
        velocity = dd_now - dd_prior
    else:
        velocity = 0.0

    # New lows: price at 20-day low
    new_lows = close.iloc[-1] <= close.iloc[-20:].min() * 1.001

    # Max DD worsening: compare current max DD to 20 days ago
    if len(close) >= lookback + 20:
        prior_segment = close.iloc[-(lookback + 20):-20]
        prior_max = (prior_segment / prior_segment.cummax() - 1).min() * 100
        max_dd_worsening = max_dd < prior_max - 1
    else:
        max_dd_worsening = False

    return DrawdownMetrics(
        dd_1m_pct=dd_1m,
        dd_3m_pct=dd_3m,
        dd_6m_pct=dd_6m,
        dd_12m_pct=dd_12m,
        max_dd_12m_pct=max_dd,
        days_since_peak=int(days_since_peak),
        drawdown_velocity=velocity,
        new_lows=new_lows,
        max_dd_worsening=max_dd_worsening,
    )


def wilder_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's Average True Range."""
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def percentile_rank(value: float, series: pd.Series) -> float:
    """Percentile rank of value within series (0-100)."""
    clean = series.dropna()
    if len(clean) == 0:
        return 50.0
    return float((clean <= value).sum() / len(clean) * 100)


def compute_volatility_metrics(ohlcv: pd.DataFrame) -> VolatilityMetrics:
    """Compute volatility-related metrics."""
    close = ohlcv["Close"].astype(float)
    high = ohlcv["High"].astype(float)
    low = ohlcv["Low"].astype(float)

    log_returns = np.log(close / close.shift(1))
    vol_20 = float(log_returns.rolling(20).std().iloc[-1] * np.sqrt(252) * 100)
    vol_60 = float(log_returns.rolling(60).std().iloc[-1] * np.sqrt(252) * 100)

    atr = wilder_atr(high, low, close, 14)
    atr_pct = float(atr.iloc[-1] / close.iloc[-1] * 100)

    # Rolling vol and ATR series for percentile (trailing 1 year)
    rolling_vol = log_returns.rolling(20).std() * np.sqrt(252) * 100
    rolling_atr_pct = atr / close * 100

    lookback = min(252, len(rolling_vol.dropna()))
    vol_series = rolling_vol.iloc[-lookback:]
    atr_series = rolling_atr_pct.iloc[-lookback:]

    vol_pctile = percentile_rank(vol_20, vol_series)
    atr_pctile = percentile_rank(atr_pct, atr_series)

    avg_pctile = (vol_pctile + atr_pctile) / 2
    vol_regime = _classify_vol_regime(avg_pctile)

    return VolatilityMetrics(
        realized_vol_20d=vol_20,
        realized_vol_60d=vol_60,
        atr_pct=atr_pct,
        atr_percentile=atr_pctile,
        vol_percentile=vol_pctile,
        vol_regime=vol_regime,
    )


def _classify_vol_regime(avg_percentile: float) -> str:
    if avg_percentile < 25:
        return "Low Volatility Regime"
    if avg_percentile < 50:
        return "Normal Volatility Regime"
    if avg_percentile < 75:
        return "Elevated Volatility Regime"
    return "High Risk Volatility Regime"


def period_return(close: pd.Series, days: int) -> float:
    """Total return over N trading days as percentage."""
    if len(close) <= days:
        days = len(close) - 1
    if days <= 0:
        return 0.0
    return (close.iloc[-1] / close.iloc[-days - 1] - 1) * 100


def compute_relative_strength(
    close: pd.Series,
    spy_close: pd.Series,
    sector_close: pd.Series,
) -> RelativeStrengthMetrics:
    """Compute relative strength metrics."""
    ret_1m = period_return(close, TRADING_DAYS["1m"])
    ret_3m = period_return(close, TRADING_DAYS["3m"])
    ret_6m = period_return(close, TRADING_DAYS["6m"])
    ret_12m = period_return(close, TRADING_DAYS["12m"])

    spy_1m = period_return(spy_close, TRADING_DAYS["1m"])
    spy_3m = period_return(spy_close, TRADING_DAYS["3m"])
    spy_6m = period_return(spy_close, TRADING_DAYS["6m"])
    spy_12m = period_return(spy_close, TRADING_DAYS["12m"])

    sec_3m = period_return(sector_close, TRADING_DAYS["3m"])
    sec_6m = period_return(sector_close, TRADING_DAYS["6m"])

    # RS percentile: stock/SPY ratio over trailing year
    aligned = pd.DataFrame({"stock": close, "spy": spy_close}).dropna()
    rs_ratio = aligned["stock"] / aligned["spy"]
    lookback = min(252, len(rs_ratio))
    rs_series = rs_ratio.iloc[-lookback:]
    current_rs = rs_series.iloc[-1]
    rs_pctile = percentile_rank(current_rs, rs_series)

    return RelativeStrengthMetrics(
        return_1m=ret_1m,
        return_3m=ret_3m,
        return_6m=ret_6m,
        return_12m=ret_12m,
        excess_spy_1m=ret_1m - spy_1m,
        excess_spy_3m=ret_3m - spy_3m,
        excess_spy_6m=ret_6m - spy_6m,
        excess_spy_12m=ret_12m - spy_12m,
        excess_sector_3m=ret_3m - sec_3m,
        excess_sector_6m=ret_6m - sec_6m,
        rs_percentile=rs_pctile,
    )


def compute_ticker_metrics(
    ticker: str,
    ohlcv: pd.DataFrame,
    spy_ohlcv: pd.DataFrame,
    sector_ohlcv: pd.DataFrame,
) -> TickerMetrics:
    """Compute all metrics for a single ticker."""
    close = ohlcv["Close"].astype(float)
    spy_close = spy_ohlcv["Close"].astype(float)
    sector_close = sector_ohlcv["Close"].astype(float)

    data_days = len(close)
    data_sufficient = data_days >= TRADING_DAYS["12m"]

    return TickerMetrics(
        ticker=ticker,
        trend=compute_trend_metrics(close),
        drawdown=compute_drawdown_metrics(close),
        volatility=compute_volatility_metrics(ohlcv),
        relative_strength=compute_relative_strength(close, spy_close, sector_close),
        data_days=data_days,
        data_sufficient=data_sufficient,
    )
