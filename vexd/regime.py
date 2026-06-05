"""Market regime assessment (SPY, QQQ, VIX)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from vexd.metrics import sma, percentile_rank


@dataclass
class MarketRegime:
    spy_trend: str
    qqq_trend: str
    vix_level: float
    vix_percentile: float
    regime: str
    regime_score: int


def _index_trend_status(close: pd.Series) -> str:
    """Determine trend status for an index."""
    current = close.iloc[-1]
    s50 = sma(close, 50).iloc[-1]
    s200 = sma(close, 200).iloc[-1]
    above_200 = current > s200
    ma50_above_200 = s50 > s200

    if above_200 and ma50_above_200:
        return "Bullish"
    if not above_200 and not ma50_above_200:
        return "Bearish"
    return "Neutral"


def compute_market_regime(
    spy_close: pd.Series,
    qqq_close: pd.Series,
    vix_close: pd.Series,
) -> MarketRegime:
    """Compute market regime metrics applied uniformly across holdings."""
    spy_trend = _index_trend_status(spy_close)
    qqq_trend = _index_trend_status(qqq_close)

    vix_level = float(vix_close.iloc[-1])
    lookback = min(252, len(vix_close))
    vix_series = vix_close.iloc[-lookback:]
    vix_pctile = percentile_rank(vix_level, vix_series)

    regime, score = _classify_regime(spy_trend, qqq_trend, vix_level, vix_pctile)

    return MarketRegime(
        spy_trend=spy_trend,
        qqq_trend=qqq_trend,
        vix_level=vix_level,
        vix_percentile=vix_pctile,
        regime=regime,
        regime_score=score,
    )


def _classify_regime(
    spy_trend: str,
    qqq_trend: str,
    vix_level: float,
    vix_pctile: float,
) -> tuple[str, int]:
    """Classify market regime and assign score."""
    bull_signals = 0
    risk_off_signals = 0

    if spy_trend == "Bullish":
        bull_signals += 1
    elif spy_trend == "Bearish":
        risk_off_signals += 1

    if qqq_trend == "Bullish":
        bull_signals += 1
    elif qqq_trend == "Bearish":
        risk_off_signals += 1

    if vix_pctile < 50:
        bull_signals += 1
    elif vix_pctile > 75:
        risk_off_signals += 1

    if vix_level < 20:
        bull_signals += 1
    elif vix_level > 25:
        risk_off_signals += 1

    if risk_off_signals >= 2:
        regime = "Risk-Off"
        score = max(0, 49 - risk_off_signals * 10)
    elif bull_signals >= 3:
        regime = "Bull"
        score = min(100, 90 + bull_signals * 2)
    else:
        regime = "Neutral"
        score = 65 + bull_signals * 5 - risk_off_signals * 5
        score = max(50, min(89, score))

    return regime, int(score)
