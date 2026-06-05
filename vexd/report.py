"""Report generation: console, Markdown, and CSV."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Optional

from tabulate import tabulate

from vexd.metrics import TickerMetrics
from vexd.regime import MarketRegime
from vexd.scoring import VEXDResult


def _fmt_pct(value: float, decimals: int = 1) -> str:
    return f"{value:.{decimals}f}%"


def build_summary_row(
    result: VEXDResult,
    metrics: TickerMetrics,
    weight: Optional[float] = None,
) -> dict:
    """Build a single row for the summary table."""
    m = metrics
    row: dict = {"Ticker": result.ticker}
    if weight is not None:
        row["Weight %"] = f"{weight:.2f}"
    row.update({
        "Price": f"${m.trend.current_price:.2f}",
        "Trend": m.trend.trend_state,
        "DD 3M": _fmt_pct(m.drawdown.dd_3m_pct),
        "DD 6M": _fmt_pct(m.drawdown.dd_6m_pct),
        "DD 12M": _fmt_pct(m.drawdown.dd_12m_pct),
        "Max DD": _fmt_pct(m.drawdown.max_dd_12m_pct),
        "Dist 200DMA": _fmt_pct(m.trend.dist_200dma_pct),
        "RS vs SPY": _fmt_pct(m.relative_strength.excess_spy_3m, decimals=1),
        "Vol Percentile": f"{m.volatility.vol_percentile:.0f}",
        "VEXD": result.vexd_score,
        "Action": result.exposure.status,
        "Reduction %": result.exposure.suggested_reduction_pct,
    })
    return row


def print_console_report(
    results: list[VEXDResult],
    metrics_map: dict[str, TickerMetrics],
    regime: MarketRegime,
    output_dir: Optional[Path] = None,
    weights: Optional[dict[str, float]] = None,
) -> tuple[Path, Path]:
    """Print full report to console and save Markdown + CSV."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if output_dir is None:
        output_dir = Path("reports")
    output_dir.mkdir(parents=True, exist_ok=True)

    md_path = output_dir / f"vexd_{timestamp}.md"
    csv_path = output_dir / f"vexd_{timestamp}.csv"

    rows = [
        build_summary_row(
            r,
            metrics_map[r.ticker],
            weights.get(r.ticker) if weights else None,
        )
        for r in results
    ]
    headers = list(rows[0].keys()) if rows else []

    # Console summary table
    table_data = [[row[h] for h in headers] for row in rows]
    print("\n" + "=" * 80)
    print("VEXD RISK OVERLAY FRAMEWORK - SUMMARY TABLE")
    print("=" * 80)
    print(tabulate(table_data, headers=headers, tablefmt="grid"))
    print()

    # Individual reports
    for result in results:
        m = metrics_map[result.ticker]
        _print_ticker_report(result, m)

    # Portfolio summary
    portfolio_text = _build_portfolio_summary(results, regime, weights)
    print(portfolio_text)

    # Save files
    md_content = _build_markdown_report(results, metrics_map, regime, rows, headers, weights)
    md_path.write_text(md_content, encoding="utf-8")

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nMarkdown report saved: {md_path}")
    print(f"CSV summary saved: {csv_path}")

    return md_path, csv_path


def _risk_assessment(result: VEXDResult, metrics: TickerMetrics) -> str:
    """Describe current deterioration level."""
    score = result.vexd_score
    if score >= 85:
        level = "minimal deterioration"
    elif score >= 65:
        level = "mild deterioration"
    elif score >= 45:
        level = "moderate deterioration"
    elif score >= 25:
        level = "significant deterioration"
    else:
        level = "severe deterioration"

    dd = metrics.drawdown
    parts = [f"Position shows {level} with VEXD score of {score}/100."]
    if dd.drawdown_velocity < -1:
        parts.append(f"Drawdown velocity is accelerating ({dd.drawdown_velocity:.1f}pp over 10 days).")
    if dd.new_lows:
        parts.append("Price is making new 20-day lows.")
    if metrics.trend.trend_state in ("Downtrend", "Severe Downtrend"):
        parts.append(f"Trend state is {metrics.trend.trend_state}.")
    return " ".join(parts)


def _executive_summary(result: VEXDResult, metrics: TickerMetrics) -> str:
    """One-paragraph executive summary."""
    m = metrics
    return (
        f"{result.ticker} is currently trading at ${m.trend.current_price:.2f} in a "
        f"{m.trend.trend_state.lower()} with a VEXD score of {result.vexd_score}/100, "
        f"warranting a '{result.exposure.status}' recommendation. "
        f"The position is {abs(m.drawdown.dd_3m_pct):.1f}% below its 3-month high and "
        f"{m.trend.dist_200dma_pct:+.1f}% from its 200-day moving average. "
        f"Relative to SPY, the stock has {'outperformed' if m.relative_strength.excess_spy_3m > 0 else 'underperformed'} "
        f"by {m.relative_strength.excess_spy_3m:+.1f}% over 3 months. "
        f"Volatility is in the {m.volatility.vol_regime.lower()} "
        f"(percentile: {m.volatility.vol_percentile:.0f})."
    )


def _print_ticker_report(result: VEXDResult, metrics: TickerMetrics) -> None:
    """Print individual stock report to console."""
    c = result.components
    print("-" * 80)
    print(f"INDIVIDUAL REPORT: {result.ticker}")
    print("-" * 80)
    print(f"\nExecutive Summary:\n{_executive_summary(result, metrics)}")
    print(f"\nVEXD Breakdown:")
    print(f"  Trend Score:              {c.trend}/100")
    print(f"  Drawdown Score:           {c.drawdown}/100")
    print(f"  Relative Strength Score:  {c.relative_strength}/100")
    print(f"  Volatility Score:         {c.volatility}/100")
    print(f"  Market Regime Score:      {c.market_regime}/100")
    print(f"  Final VEXD Score:         {result.vexd_score}/100")
    print(f"\nKey Drivers:")
    for driver in result.key_drivers:
        print(f"  - {driver}")
    print(f"\nRisk Assessment:\n{_risk_assessment(result, metrics)}")
    print(f"\nRecommended Action: {result.exposure.status}")
    print(f"Suggested Reduction: {result.exposure.suggested_reduction_pct}%")
    print(f"Confidence: {result.confidence} - {result.confidence_reason}")
    print()


def _build_portfolio_summary(
    results: list[VEXDResult],
    regime: MarketRegime,
    weights: Optional[dict[str, float]] = None,
) -> str:
    """Build portfolio-level summary text."""
    if not results:
        return "No holdings analyzed."

    scores = [r.vexd_score for r in results]
    avg_vexd = sum(scores) / len(scores)
    med_vexd = median(scores)
    highest = max(results, key=lambda r: r.vexd_score)
    lowest = min(results, key=lambda r: r.vexd_score)

    total_reduction = sum(r.exposure.suggested_reduction_pct for r in results)
    action_holdings = [r.ticker for r in results if r.exposure.suggested_reduction_pct > 0]
    exit_candidates = [r.ticker for r in results if r.exposure.action == "Exit"]
    strongest = sorted(results, key=lambda r: r.vexd_score, reverse=True)[:3]

    # Weighted statistics (position-size weighted)
    weighted_lines: list[str] = []
    posture_basis = avg_vexd
    if weights:
        total_w = sum(weights.get(r.ticker, 0.0) for r in results)
        if total_w > 0:
            w_vexd = sum(r.vexd_score * weights.get(r.ticker, 0.0) for r in results) / total_w
            # Capital to trim = sum(weight% x reduction%) across holdings,
            # expressed as a share of total portfolio capital.
            capital_to_trim = sum(
                weights.get(r.ticker, 0.0) * r.exposure.suggested_reduction_pct / 100.0
                for r in results
            )
            weighted_action = sum(
                weights.get(r.ticker, 0.0)
                for r in results
                if r.exposure.suggested_reduction_pct > 0
            )
            weighted_exit = sum(weights.get(r.ticker, 0.0) for r in exit_candidates_w(results))
            posture_basis = w_vexd
            weighted_lines = [
                "",
                "Weighted Statistics (by position size):",
                f"  Invested weight covered:    {total_w:.2f}%",
                f"  Weighted average VEXD:       {w_vexd:.1f}",
                f"  Capital flagged for trim:    {weighted_action:.2f}% of portfolio (gross weight in holdings needing action)",
                f"  Suggested capital to raise:  {capital_to_trim:.2f}% of portfolio moved to cash",
                f"  Weight in exit candidates:   {weighted_exit:.2f}% of portfolio",
            ]

    if posture_basis >= 75:
        portfolio_regime = "Risk-On"
    elif posture_basis >= 55:
        portfolio_regime = "Neutral"
    elif posture_basis >= 35:
        portfolio_regime = "Defensive"
    else:
        portfolio_regime = "High Risk"

    lines = [
        "=" * 80,
        "PORTFOLIO SUMMARY",
        "=" * 80,
        "",
        "Portfolio Statistics:",
        f"  Number of holdings:     {len(results)}",
        f"  Average VEXD:           {avg_vexd:.1f}",
        f"  Median VEXD:            {med_vexd:.1f}",
        f"  Highest VEXD:           {highest.ticker} ({highest.vexd_score})",
        f"  Lowest VEXD:            {lowest.ticker} ({lowest.vexd_score})",
    ]
    lines.extend(weighted_lines)
    lines.extend([
        "",
        "Exposure Recommendations:",
        f"  Total reduction suggested: {total_reduction}% (sum across holdings)",
        f"  Holdings requiring action ({len(action_holdings)}): {', '.join(action_holdings) if action_holdings else 'None'}",
        f"  Exit candidates:           {', '.join(exit_candidates) if exit_candidates else 'None'}",
        f"  Strongest holdings:        {', '.join(f'{r.ticker} ({r.vexd_score})' for r in strongest)}",
        "",
        "Regime Assessment:",
        f"  Market Regime:     {regime.regime} (SPY: {regime.spy_trend}, QQQ: {regime.qqq_trend}, VIX: {regime.vix_level:.1f})",
        f"  Portfolio Posture: {portfolio_regime}" + (" (weighted)" if weights else ""),
        "",
    ])
    return "\n".join(lines)


def exit_candidates_w(results: list[VEXDResult]) -> list[VEXDResult]:
    """Helper: holdings flagged as exit candidates."""
    return [r for r in results if r.exposure.action == "Exit"]


def _build_markdown_report(
    results: list[VEXDResult],
    metrics_map: dict[str, TickerMetrics],
    regime: MarketRegime,
    rows: list[dict],
    headers: list[str],
    weights: Optional[dict[str, float]] = None,
) -> str:
    """Build full Markdown report."""
    lines = [
        "# VEXD Risk Overlay Framework Report",
        f"\nGenerated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## Summary Table",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]

    for row in rows:
        lines.append("| " + " | ".join(str(row[h]) for h in headers) + " |")

    lines.append("")
    lines.append("## Individual Stock Reports")
    lines.append("")

    for result in results:
        m = metrics_map[result.ticker]
        c = result.components
        lines.extend([
            f"### {result.ticker}",
            "",
            "#### Executive Summary",
            _executive_summary(result, m),
            "",
            "#### VEXD Breakdown",
            f"- Trend Score: **{c.trend}/100**",
            f"- Drawdown Score: **{c.drawdown}/100**",
            f"- Relative Strength Score: **{c.relative_strength}/100**",
            f"- Volatility Score: **{c.volatility}/100**",
            f"- Market Regime Score: **{c.market_regime}/100**",
            f"- **Final VEXD Score: {result.vexd_score}/100**",
            "",
            "#### Key Drivers",
        ])
        for driver in result.key_drivers:
            lines.append(f"- {driver}")
        lines.extend([
            "",
            "#### Risk Assessment",
            _risk_assessment(result, m),
            "",
            "#### Recommended Action",
            f"- **Action:** {result.exposure.status}",
            f"- **Suggested Reduction:** {result.exposure.suggested_reduction_pct}%",
            f"- **Target Exposure:** {result.exposure.target_exposure_pct}%",
            f"- **Confidence:** {result.confidence} - {result.confidence_reason}",
            "",
        ])

    lines.append("## Portfolio Summary")
    lines.append("")
    lines.append("```")
    lines.append(_build_portfolio_summary(results, regime, weights))
    lines.append("```")

    return "\n".join(lines)
