"""VEXD component scoring and final score calculation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from vexd.exposure import ExposureRecommendation, get_exposure_recommendation
from vexd.metrics import TickerMetrics
from vexd.regime import MarketRegime


@dataclass
class ComponentScores:
    trend: int
    drawdown: int
    relative_strength: int
    volatility: int
    market_regime: int


@dataclass
class VEXDResult:
    ticker: str
    components: ComponentScores
    vexd_score: int
    exposure: ExposureRecommendation
    confidence: str
    confidence_reason: str
    key_drivers: list[str]


TREND_BANDS = {
    "Strong Uptrend": (90, 100),
    "Uptrend": (75, 89),
    "Neutral": (55, 74),
    "Weakening": (35, 54),
    "Downtrend": (15, 34),
    "Severe Downtrend": (0, 14),
}


def _score_within_band(band: tuple[int, int], position: float) -> int:
    """Map a 0-1 position within a score band."""
    low, high = band
    position = max(0.0, min(1.0, position))
    return int(round(low + position * (high - low)))


def score_trend(metrics: TickerMetrics) -> int:
    """Trend Score (30% weight)."""
    t = metrics.trend
    band = TREND_BANDS.get(t.trend_state, (55, 74))

    # Position within band based on distance from 200DMA and slope
    if t.dist_200dma_pct >= 10:
        position = 1.0
    elif t.dist_200dma_pct >= 0:
        position = 0.6 + (t.dist_200dma_pct / 10) * 0.4
    elif t.dist_200dma_pct >= -10:
        position = 0.3 + ((t.dist_200dma_pct + 10) / 10) * 0.3
    else:
        position = max(0.0, 0.3 + (t.dist_200dma_pct + 10) / 20 * 0.3)

    if t.sma_200_slope_pct > 0:
        position = min(1.0, position + 0.1)
    elif t.sma_200_slope_pct < -1:
        position = max(0.0, position - 0.15)

    return _score_within_band(band, position)


def score_drawdown(metrics: TickerMetrics) -> int:
    """Drawdown Score (25% weight)."""
    dd = abs(metrics.drawdown.dd_3m_pct)

    if dd <= 5:
        base = 100
    elif dd <= 10:
        base = 80
    elif dd <= 15:
        base = 60
    elif dd <= 20:
        base = 40
    elif dd <= 30:
        base = 20
    else:
        base = 0

    d = metrics.drawdown
    penalty = 0
    if d.drawdown_velocity < -2:
        penalty += 15
    elif d.drawdown_velocity < -1:
        penalty += 8
    if d.new_lows:
        penalty += 10
    if d.max_dd_worsening:
        penalty += 10

    return max(0, base - penalty)


def _excess_to_score(avg_excess: float) -> int:
    """Map average excess return to relative strength score."""
    if avg_excess >= 10:
        return _score_within_band((90, 100), min(1.0, avg_excess / 20))
    if avg_excess >= 3:
        return _score_within_band((75, 89), (avg_excess - 3) / 7)
    if avg_excess >= -3:
        return _score_within_band((50, 74), (avg_excess + 3) / 6)
    if avg_excess >= -10:
        return _score_within_band((25, 49), (avg_excess + 10) / 7)
    return _score_within_band((0, 24), max(0.0, (avg_excess + 20) / 10))


def score_relative_strength(metrics: TickerMetrics) -> int:
    """Relative Strength Score (20% weight)."""
    rs = metrics.relative_strength
    avg_excess = (
        rs.excess_spy_3m * 0.35
        + rs.excess_spy_6m * 0.35
        + rs.excess_sector_3m * 0.15
        + rs.excess_sector_6m * 0.15
    )
    base = _excess_to_score(avg_excess)

    # Adjust by RS percentile
    if rs.rs_percentile >= 75:
        base = min(100, base + 5)
    elif rs.rs_percentile <= 25:
        base = max(0, base - 5)

    return int(base)


def score_volatility(metrics: TickerMetrics) -> int:
    """Volatility Score (15% weight). Inverted percentile: low vol = high score."""
    v = metrics.volatility
    avg_pctile = (v.vol_percentile + v.atr_percentile) / 2

    if avg_pctile < 25:
        return _score_within_band((90, 100), 1 - avg_pctile / 25)
    if avg_pctile < 50:
        return _score_within_band((70, 89), 1 - (avg_pctile - 25) / 25)
    if avg_pctile < 75:
        return _score_within_band((40, 69), 1 - (avg_pctile - 50) / 25)
    return _score_within_band((0, 39), 1 - (avg_pctile - 75) / 25)


def score_market_regime(regime: MarketRegime) -> int:
    """Market Regime Score (10% weight) - uniform across holdings."""
    return regime.regime_score


def compute_confidence(components: ComponentScores, data_sufficient: bool) -> tuple[str, str]:
    """Determine confidence level based on data and score agreement."""
    scores = [
        components.trend,
        components.drawdown,
        components.relative_strength,
        components.volatility,
        components.market_regime,
    ]
    std = float(np.std(scores))

    if not data_sufficient:
        return "Low", "Insufficient historical data (< 252 trading days) reduces metric reliability."

    if std <= 15:
        return "High", "Component scores are aligned, indicating consistent risk signals across dimensions."
    if std <= 25:
        return "Medium", "Moderate dispersion across component scores; some conflicting risk signals present."
    return "Low", "High dispersion across component scores suggests mixed or conflicting risk signals."


def identify_key_drivers(
    components: ComponentScores,
    metrics: TickerMetrics,
) -> list[str]:
    """Identify primary metrics driving the VEXD score."""
    drivers = []
    m = metrics

    # Sort components by deviation from neutral (50)
    comp_map = {
        "Trend": (components.trend, m.trend.trend_state, m.trend.dist_200dma_pct),
        "Drawdown": (components.drawdown, f"3M DD {m.drawdown.dd_3m_pct:.1f}%", m.drawdown.dd_3m_pct),
        "Relative Strength": (components.relative_strength, f"3M vs SPY {m.relative_strength.excess_spy_3m:+.1f}%", m.relative_strength.excess_spy_3m),
        "Volatility": (components.volatility, m.volatility.vol_regime, m.volatility.vol_percentile),
    }

    sorted_comps = sorted(comp_map.items(), key=lambda x: abs(x[1][0] - 50), reverse=True)

    for name, (score, detail, _) in sorted_comps[:3]:
        direction = "supporting" if score >= 60 else "deteriorating" if score < 40 else "neutral"
        drivers.append(f"{name} ({score}/100, {direction}): {detail}")

    return drivers


def compute_vexd(
    metrics: TickerMetrics,
    regime: MarketRegime,
) -> VEXDResult:
    """Compute full VEXD result for a ticker."""
    components = ComponentScores(
        trend=score_trend(metrics),
        drawdown=score_drawdown(metrics),
        relative_strength=score_relative_strength(metrics),
        volatility=score_volatility(metrics),
        market_regime=score_market_regime(regime),
    )

    raw = (
        0.30 * components.trend
        + 0.25 * components.drawdown
        + 0.20 * components.relative_strength
        + 0.15 * components.volatility
        + 0.10 * components.market_regime
    )
    vexd_score = int(round(raw))

    exposure = get_exposure_recommendation(vexd_score)
    confidence, confidence_reason = compute_confidence(components, metrics.data_sufficient)
    key_drivers = identify_key_drivers(components, metrics)

    return VEXDResult(
        ticker=metrics.ticker,
        components=components,
        vexd_score=vexd_score,
        exposure=exposure,
        confidence=confidence,
        confidence_reason=confidence_reason,
        key_drivers=key_drivers,
    )
