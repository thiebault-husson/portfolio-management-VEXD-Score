"""Professional PDF report generation for the VEXD Risk Overlay Framework.

Builds a multi-section institutional risk report using reportlab:
    1. Executive Summary
    2. Data Sources
    3. Methodology
    4. How to Interpret Results
    5. Portfolio Overview
    6. Summary Table
    7. Recommended Trim Percentages
    8. Disclaimer
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from statistics import median, pstdev
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from vexd.metrics import TickerMetrics
from vexd.regime import MarketRegime
from vexd.report import _executive_summary, _risk_assessment
from vexd.scoring import VEXDResult

# Brand palette
NAVY = colors.HexColor("#1f3a5f")
STEEL = colors.HexColor("#2c5282")
LIGHT = colors.HexColor("#eef2f7")
MIDGRAY = colors.HexColor("#5a6b7b")
GREEN = colors.HexColor("#1b7f4b")
AMBER = colors.HexColor("#b7791f")
RED = colors.HexColor("#9b2c2c")
GRID = colors.HexColor("#c5ced8")


def _action_color(reduction: int) -> colors.Color:
    """Color a recommendation by trim severity."""
    if reduction == 0:
        return GREEN
    if reduction <= 20:
        return AMBER
    return RED


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    styles: dict[str, ParagraphStyle] = {}
    styles["title"] = ParagraphStyle(
        "VTitle", parent=base["Title"], fontName="Helvetica-Bold",
        fontSize=24, leading=28, textColor=NAVY, spaceAfter=6,
    )
    styles["subtitle"] = ParagraphStyle(
        "VSubtitle", parent=base["Normal"], fontName="Helvetica",
        fontSize=12, leading=16, textColor=MIDGRAY, spaceAfter=2,
    )
    styles["h1"] = ParagraphStyle(
        "VH1", parent=base["Heading1"], fontName="Helvetica-Bold",
        fontSize=15, leading=18, textColor=NAVY, spaceBefore=14, spaceAfter=6,
    )
    styles["h2"] = ParagraphStyle(
        "VH2", parent=base["Heading2"], fontName="Helvetica-Bold",
        fontSize=11.5, leading=14, textColor=STEEL, spaceBefore=8, spaceAfter=4,
    )
    styles["body"] = ParagraphStyle(
        "VBody", parent=base["Normal"], fontName="Helvetica",
        fontSize=9.5, leading=14, alignment=TA_JUSTIFY, spaceAfter=6,
    )
    styles["bullet"] = ParagraphStyle(
        "VBullet", parent=base["Normal"], fontName="Helvetica",
        fontSize=9.5, leading=13, leftIndent=14, bulletIndent=4, spaceAfter=2,
    )
    styles["small"] = ParagraphStyle(
        "VSmall", parent=base["Normal"], fontName="Helvetica",
        fontSize=8, leading=10, textColor=MIDGRAY,
    )
    styles["cell"] = ParagraphStyle(
        "VCell", parent=base["Normal"], fontName="Helvetica",
        fontSize=7.2, leading=8.6,
    )
    styles["cellb"] = ParagraphStyle(
        "VCellB", parent=base["Normal"], fontName="Helvetica-Bold",
        fontSize=7.2, leading=8.6,
    )
    styles["code"] = ParagraphStyle(
        "VCode", parent=base["Code"], fontName="Courier",
        fontSize=8.5, leading=12, textColor=colors.HexColor("#223"),
        backColor=LIGHT, borderPadding=6, spaceBefore=4, spaceAfter=8,
    )
    return styles


def _portfolio_stats(
    results: list[VEXDResult],
    weights: Optional[dict[str, float]],
) -> dict:
    """Compute portfolio-level aggregates."""
    scores = [r.vexd_score for r in results]
    stats = {
        "n": len(results),
        "avg": sum(scores) / len(scores),
        "median": median(scores),
        "stdev": pstdev(scores) if len(scores) > 1 else 0.0,
        "highest": max(results, key=lambda r: r.vexd_score),
        "lowest": min(results, key=lambda r: r.vexd_score),
        "action_holdings": [r for r in results if r.exposure.suggested_reduction_pct > 0],
        "exit_candidates": [r for r in results if r.exposure.action == "Exit"],
        "strongest": sorted(results, key=lambda r: r.vexd_score, reverse=True)[:5],
        "weakest": sorted(results, key=lambda r: r.vexd_score)[:5],
        "weighted": None,
    }
    if weights:
        total_w = sum(weights.get(r.ticker, 0.0) for r in results)
        if total_w > 0:
            w_vexd = sum(r.vexd_score * weights.get(r.ticker, 0.0) for r in results) / total_w
            capital_to_raise = sum(
                weights.get(r.ticker, 0.0) * r.exposure.suggested_reduction_pct / 100.0
                for r in results
            )
            weight_action = sum(
                weights.get(r.ticker, 0.0)
                for r in stats["action_holdings"]
            )
            weight_exit = sum(weights.get(r.ticker, 0.0) for r in stats["exit_candidates"])
            stats["weighted"] = {
                "total_w": total_w,
                "w_vexd": w_vexd,
                "capital_to_raise": capital_to_raise,
                "weight_action": weight_action,
                "weight_exit": weight_exit,
            }
    basis = stats["weighted"]["w_vexd"] if stats["weighted"] else stats["avg"]
    if basis >= 75:
        stats["posture"] = "Risk-On"
    elif basis >= 55:
        stats["posture"] = "Neutral"
    elif basis >= 35:
        stats["posture"] = "Defensive"
    else:
        stats["posture"] = "High Risk"
    return stats


def _header_footer(canvas, doc):
    """Draw running header rule and footer with page number."""
    canvas.saveState()
    width, height = letter
    canvas.setStrokeColor(GRID)
    canvas.setLineWidth(0.5)
    canvas.line(0.6 * inch, height - 0.55 * inch, width - 0.6 * inch, height - 0.55 * inch)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MIDGRAY)
    canvas.drawString(0.6 * inch, height - 0.5 * inch, "VEXD Risk Overlay Framework")
    canvas.drawRightString(
        width - 0.6 * inch, height - 0.5 * inch,
        datetime.now().strftime("%B %d, %Y"),
    )
    canvas.line(0.6 * inch, 0.5 * inch, width - 0.6 * inch, 0.5 * inch)
    canvas.drawString(0.6 * inch, 0.36 * inch, "Confidential - Internal Risk Management")
    canvas.drawRightString(width - 0.6 * inch, 0.36 * inch, f"Page {doc.page}")
    canvas.restoreState()


def _bullets(items: list[str], style: ParagraphStyle) -> list:
    return [Paragraph(f"\u2022&nbsp;&nbsp;{txt}", style) for txt in items]


def generate_pdf_report(
    results: list[VEXDResult],
    metrics_map: dict[str, TickerMetrics],
    regime: MarketRegime,
    output_path: Path,
    weights: Optional[dict[str, float]] = None,
) -> Path:
    """Render the full VEXD report to a PDF file."""
    st = _styles()
    stats = _portfolio_stats(results, weights)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=letter,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch,
        topMargin=0.75 * inch, bottomMargin=0.7 * inch,
        title="VEXD Risk Overlay Framework - Portfolio Risk Assessment",
        author="Quantitative Portfolio Risk Analysis",
    )
    story: list = []

    story += _cover(st, stats, regime, results)
    story.append(PageBreak())
    story += _executive_summary_section(st, stats, regime, weights)
    story += _data_sources_section(st, regime)
    story.append(PageBreak())
    story += _methodology_section(st)
    story.append(PageBreak())
    story += _interpretation_section(st)
    story.append(PageBreak())
    story += _portfolio_overview_section(st, stats, regime, weights, results)
    story.append(PageBreak())
    story += _summary_table_section(st, results, metrics_map, weights)
    story.append(PageBreak())
    story += _trim_section(st, results, weights, stats)
    story += _disclaimer_section(st)

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return output_path


def _cover(st, stats, regime: MarketRegime, results) -> list:
    posture = stats["posture"]
    posture_col = {
        "Risk-On": GREEN, "Neutral": STEEL, "Defensive": AMBER, "High Risk": RED,
    }.get(posture, STEEL)
    flow = [
        Spacer(1, 1.6 * inch),
        Paragraph("VEXD Risk Overlay Framework", st["title"]),
        Paragraph("Portfolio Risk Assessment &amp; Exposure Management Report", st["subtitle"]),
        Spacer(1, 0.15 * inch),
        HRFlowable(width="100%", thickness=1.2, color=NAVY),
        Spacer(1, 0.3 * inch),
        Paragraph(
            "A systematic evaluation of <b>risk deterioration</b> across portfolio holdings "
            "using the VEXD methodology (Volatility, Exposure, Trend, Drawdown). This report "
            "measures trend health, drawdown severity, volatility regime, relative-strength "
            "deterioration, and market-regime risk to recommend exposure adjustments. It is a "
            "capital-preservation tool and does <b>not</b> forecast prices.",
            st["body"],
        ),
        Spacer(1, 0.35 * inch),
    ]
    w = stats["weighted"]
    headline = [
        ["Holdings analyzed", str(stats["n"])],
        ["Weighted average VEXD", f"{w['w_vexd']:.1f}" if w else f"{stats['avg']:.1f}"],
        ["Portfolio posture", posture],
        ["Market regime", f"{regime.regime} (VIX {regime.vix_level:.1f})"],
        ["Suggested capital to raise", f"{w['capital_to_raise']:.1f}% to cash" if w else "n/a"],
        ["Holdings requiring action", f"{len(stats['action_holdings'])} of {stats['n']}"],
    ]
    tbl = Table(headline, colWidths=[2.6 * inch, 3.7 * inch])
    tbl.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("TEXTCOLOR", (0, 0), (0, -1), NAVY),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, LIGHT]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("TEXTCOLOR", (1, 2), (1, 2), posture_col),
        ("FONTNAME", (1, 2), (1, 2), "Helvetica-Bold"),
    ]))
    flow.append(tbl)
    flow.append(Spacer(1, 0.5 * inch))
    flow.append(Paragraph(
        f"Prepared: {datetime.now().strftime('%B %d, %Y at %H:%M')} &nbsp;|&nbsp; "
        "Data source: Yahoo Finance (yfinance)", st["small"]))
    return flow


def _executive_summary_section(st, stats, regime: MarketRegime, weights) -> list:
    w = stats["weighted"]
    exits = stats["exit_candidates"]
    weakest = stats["weakest"]
    strongest = stats["strongest"]

    flow = [Paragraph("1. Executive Summary", st["h1"]),
            HRFlowable(width="100%", thickness=0.6, color=GRID), Spacer(1, 4)]

    posture = stats["posture"]
    avg_basis = f"{w['w_vexd']:.1f} (position-weighted)" if w else f"{stats['avg']:.1f}"
    p1 = (
        f"Across {stats['n']} holdings, the portfolio carries a weighted-average VEXD score of "
        f"<b>{avg_basis}</b>, placing it in a <b>{posture}</b> posture. The broad market is in a "
        f"<b>{regime.regime}</b> regime (SPY {regime.spy_trend.lower()}, QQQ {regime.qqq_trend.lower()}, "
        f"VIX {regime.vix_level:.1f}, {regime.vix_percentile:.0f}th percentile), which supports risk-taking "
        f"at the index level even where individual names are deteriorating."
    )
    flow.append(Paragraph(p1, st["body"]))

    if w:
        p2 = (
            f"On a capital basis, <b>{w['weight_action']:.1f}%</b> of portfolio weight sits in holdings "
            f"flagged for action. Applying the recommended per-position trims would raise approximately "
            f"<b>{w['capital_to_raise']:.1f}%</b> of total portfolio value to cash, with "
            f"<b>{w['weight_exit']:.1f}%</b> currently in full-exit candidates."
        )
        flow.append(Paragraph(p2, st["body"]))

    flow.append(Paragraph("Highest-priority risk reductions", st["h2"]))
    items = []
    for r in weakest:
        wt = f", {weights.get(r.ticker, 0.0):.2f}% weight" if weights else ""
        items.append(
            f"<b>{r.ticker}</b> (VEXD {r.vexd_score}{wt}): {r.exposure.status} - "
            f"trim {r.exposure.suggested_reduction_pct}%."
        )
    flow += _bullets(items, st["bullet"])

    flow.append(Paragraph("Strongest holdings (maintain exposure)", st["h2"]))
    s_items = [
        f"<b>{r.ticker}</b> (VEXD {r.vexd_score}): {r.exposure.status}."
        for r in strongest
    ]
    flow += _bullets(s_items, st["bullet"])
    return flow


def _data_sources_section(st, regime: MarketRegime) -> list:
    flow = [Paragraph("2. Data Sources", st["h1"]),
            HRFlowable(width="100%", thickness=0.6, color=GRID), Spacer(1, 4)]
    flow.append(Paragraph(
        "All price and volatility data are sourced from <b>Yahoo Finance</b> via the open-source "
        "<font name='Courier'>yfinance</font> Python library. The framework uses daily, "
        "split- and dividend-adjusted OHLCV history over a trailing two-year window, which provides "
        "sufficient depth for 200-day moving averages, 12-month (252 trading day) return and drawdown "
        "windows, and trailing-one-year percentile rankings.", st["body"]))

    rows = [
        ["Input", "Symbol / Source", "Role in the framework"],
        ["Equity / ETF prices", "Per-holding (yfinance)", "Trend, drawdown, volatility, returns"],
        ["Broad market", "SPY (S&P 500 ETF)", "Relative-strength benchmark; market trend"],
        ["Growth / tech market", "QQQ (Nasdaq-100 ETF)", "Secondary market-regime confirmation"],
        ["Volatility index", "^VIX (CBOE)", "Market-regime stress gauge"],
        ["Sector benchmarks", "SPDR sector ETFs (XLK, XLY, XLV, XLI, XLF, XLC, ...)", "Sector-relative strength"],
    ]
    tbl = Table(rows, colWidths=[1.5 * inch, 2.3 * inch, 2.5 * inch])
    tbl.setStyle(_grid_style(header=True))
    flow.append(tbl)
    flow.append(Spacer(1, 6))
    flow.append(Paragraph(
        "Sector ETFs are assigned per holding (broad-market and thematic funds map to SPY, "
        "where a single sector is not representative). Reputable, widely cited formula definitions "
        "underpin every metric; see Section 3.", st["small"]))
    return flow


def _methodology_section(st) -> list:
    flow = [Paragraph("3. Methodology", st["h1"]),
            HRFlowable(width="100%", thickness=0.6, color=GRID), Spacer(1, 4)]
    flow.append(Paragraph(
        "VEXD produces a single 0-100 score per holding, where 100 represents the strongest "
        "risk-adjusted position and 0 the highest deterioration risk. The score is a weighted "
        "blend of five components:", st["body"]))

    comp = [
        ["Component", "Weight", "What it measures"],
        ["Trend", "30%", "Price vs 50/200-DMA, MA ordering, 200-DMA slope, distance from 200-DMA"],
        ["Drawdown", "25%", "Decline from 3M high, velocity of decline, new lows, worsening max drawdown"],
        ["Relative Strength", "20%", "Excess return vs SPY (3M/6M) and vs sector ETF; RS percentile"],
        ["Volatility", "15%", "Realized-vol and ATR percentiles vs the name's own trailing year"],
        ["Market Regime", "10%", "SPY/QQQ trend and VIX level/percentile (applied uniformly)"],
    ]
    tbl = Table(comp, colWidths=[1.4 * inch, 0.7 * inch, 4.2 * inch])
    tbl.setStyle(_grid_style(header=True))
    flow.append(tbl)

    flow.append(Paragraph("Core formulas", st["h2"]))
    flow.append(Preformatted(
        "Annualized realized volatility:\n"
        "    sigma = stdev(daily log returns) x sqrt(252)\n\n"
        "Average True Range (Wilder, 14-period):\n"
        "    TR  = max(High-Low, |High-PrevClose|, |Low-PrevClose|)\n"
        "    ATR = Wilder_EMA(TR, 14);   ATR% = ATR / Close x 100\n\n"
        "Drawdown from a rolling peak:\n"
        "    Drawdown = (Price / RollingPeak) - 1\n\n"
        "Relative strength:\n"
        "    Excess Return = Stock Return - Benchmark Return\n\n"
        "Final score:\n"
        "    VEXD = 0.30*Trend + 0.25*Drawdown + 0.20*RS\n"
        "         + 0.15*Volatility + 0.10*Regime   (rounded)",
        st["code"]))

    flow.append(Paragraph(
        "Sources: annualized volatility scaling by the square root of time and the Wilder ATR "
        "definition are standard references (e.g., Investopedia entries on Volatility, Average True "
        "Range, and Drawdown; Wilder, <i>New Concepts in Technical Trading Systems</i>, 1978).",
        st["small"]))

    flow.append(Paragraph("Component scoring bands", st["h2"]))
    bands = [
        ["Trend state", "Trend score"],
        ["Strong Uptrend", "90-100"],
        ["Uptrend", "75-89"],
        ["Neutral", "55-74"],
        ["Weakening", "35-54"],
        ["Downtrend", "15-34"],
        ["Severe Downtrend", "0-14"],
    ]
    dd = [
        ["3M Drawdown", "Drawdown score"],
        ["0 to 5%", "100"],
        ["5 to 10%", "80"],
        ["10 to 15%", "60"],
        ["15 to 20%", "40"],
        ["20 to 30%", "20"],
        ["> 30%", "0"],
    ]
    t1 = Table(bands, colWidths=[1.6 * inch, 1.1 * inch])
    t1.setStyle(_grid_style(header=True))
    t2 = Table(dd, colWidths=[1.6 * inch, 1.1 * inch])
    t2.setStyle(_grid_style(header=True))
    side = Table([[t1, t2]], colWidths=[3.0 * inch, 3.0 * inch])
    side.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 12)]))
    flow.append(side)
    flow.append(Paragraph(
        "Drawdown scores are reduced when decline velocity is accelerating, new lows are printing, "
        "or the 12-month maximum drawdown is worsening. Volatility and relative-strength components "
        "use analogous bands (low volatility and outperformance score high).", st["small"]))
    return flow


def _interpretation_section(st) -> list:
    flow = [Paragraph("4. How to Interpret the Results", st["h1"]),
            HRFlowable(width="100%", thickness=0.6, color=GRID), Spacer(1, 4)]
    flow.append(Paragraph(
        "Each holding maps to an exposure recommendation through a fixed VEXD ladder. The score "
        "answers a single question: <i>how much of this position should be carried given current "
        "risk conditions?</i> It is not a buy/sell timing signal or a valuation opinion.", st["body"]))

    ladder = [
        ["VEXD", "Status", "Suggested reduction", "Target exposure"],
        ["85-100", "Strong Hold", "0%", "100%"],
        ["75-84", "Hold", "0-5%", "95-100%"],
        ["65-74", "Light Trim", "10%", "90%"],
        ["55-64", "Moderate Trim", "20%", "80%"],
        ["45-54", "Significant Trim", "35%", "65%"],
        ["35-44", "Aggressive Reduction", "50%", "50%"],
        ["25-34", "Defensive Position", "75%", "25%"],
        ["0-24", "Exit Candidate", "100%", "0%"],
    ]
    tbl = Table(ladder, colWidths=[0.9 * inch, 1.9 * inch, 1.9 * inch, 1.6 * inch])
    style = _grid_style(header=True)
    # Color status cells by severity
    severity = [GREEN, GREEN, AMBER, AMBER, RED, RED, RED, RED]
    for i, col in enumerate(severity, start=1):
        style.add("TEXTCOLOR", (1, i), (1, i), col)
        style.add("FONTNAME", (1, i), (1, i), "Helvetica-Bold")
    tbl.setStyle(style)
    flow.append(tbl)

    flow.append(Paragraph("Reading an individual holding", st["h2"]))
    flow += _bullets([
        "<b>Trend state</b> tells you whether price structure is intact (above rising 50/200-DMAs) "
        "or breaking down (below a falling 200-DMA).",
        "<b>Drawdown columns (3M/6M/12M, Max)</b> quantify how far and how fast a name has fallen "
        "from recent peaks - the core capital-preservation signal.",
        "<b>Dist 200-DMA</b> shows trend extension: large positive values flag momentum (and "
        "stretch risk); negative values confirm a broken trend.",
        "<b>RS vs SPY</b> isolates idiosyncratic deterioration - underperformance during a bull "
        "regime is an early warning even before drawdowns appear.",
        "<b>Vol percentile</b> contextualizes risk against the name's own history; high percentiles "
        "mean today's volatility is elevated versus normal.",
        "<b>Confidence</b> reflects data sufficiency and the agreement among the five components; "
        "widely dispersed components lower confidence.",
    ], st["bullet"])
    flow.append(Paragraph(
        "Practical use: prioritize the largest <i>weight x recommended reduction</i> items first, "
        "since they free the most risk capital per action. A high VEXD in a Risk-Off regime still "
        "warrants vigilance because the 10% regime component is applied uniformly.", st["body"]))
    return flow


def _portfolio_overview_section(st, stats, regime: MarketRegime, weights, results) -> list:
    w = stats["weighted"]
    flow = [Paragraph("5. Portfolio Overview", st["h1"]),
            HRFlowable(width="100%", thickness=0.6, color=GRID), Spacer(1, 4)]

    left_rows = [
        ["Statistic", "Value"],
        ["Number of holdings", str(stats["n"])],
        ["Average VEXD (equal-weight)", f"{stats['avg']:.1f}"],
        ["Median VEXD", f"{stats['median']:.1f}"],
        ["VEXD dispersion (std dev)", f"{stats['stdev']:.1f}"],
        ["Highest VEXD", f"{stats['highest'].ticker} ({stats['highest'].vexd_score})"],
        ["Lowest VEXD", f"{stats['lowest'].ticker} ({stats['lowest'].vexd_score})"],
    ]
    if w:
        left_rows += [
            ["Weighted average VEXD", f"{w['w_vexd']:.1f}"],
            ["Capital to raise (to cash)", f"{w['capital_to_raise']:.1f}%"],
            ["Weight needing action", f"{w['weight_action']:.1f}%"],
            ["Weight in exit candidates", f"{w['weight_exit']:.1f}%"],
        ]
    lt = Table(left_rows, colWidths=[2.5 * inch, 1.6 * inch])
    lt.setStyle(_grid_style(header=True))

    regime_rows = [
        ["Market regime input", "Reading"],
        ["SPY trend", regime.spy_trend],
        ["QQQ trend", regime.qqq_trend],
        ["VIX level", f"{regime.vix_level:.1f}"],
        ["VIX percentile (1y)", f"{regime.vix_percentile:.0f}"],
        ["Regime classification", regime.regime],
        ["Regime score (uniform)", str(regime.regime_score)],
        ["Portfolio posture", stats["posture"]],
    ]
    rt = Table(regime_rows, colWidths=[2.1 * inch, 1.5 * inch])
    rt.setStyle(_grid_style(header=True))

    two = Table([[lt, rt]], colWidths=[4.3 * inch, 3.8 * inch])
    two.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    flow.append(two)

    flow.append(Paragraph(
        "Holdings sorted from weakest to strongest. Bar color reflects the recommended action "
        "(green = hold, amber = light/moderate trim, red = significant reduction or exit).",
        st["small"]))
    flow.append(Spacer(1, 4))
    chart = _draw_bars(sorted(results, key=lambda r: r.vexd_score))
    if chart is not None:
        flow.append(chart)
    return flow


def _draw_bars(results):
    try:
        from reportlab.graphics.shapes import Drawing, String, Rect, Line
    except Exception:
        return None

    n = len(results)
    if n == 0:
        return None
    row_h = 13
    top_pad = 6
    chart_w = 6.9 * inch
    label_w = 42
    track_w = chart_w - label_w - 36
    height = top_pad * 2 + n * row_h
    d = Drawing(chart_w, height)

    # Reference gridlines at 25/50/75
    for mark in (25, 50, 75):
        x = label_w + track_w * mark / 100.0
        d.add(Line(x, 0, x, height, strokeColor=GRID, strokeWidth=0.4, strokeDashArray=[2, 2]))
        d.add(String(x, height - 4, str(mark), fontName="Helvetica", fontSize=5.5,
                     fillColor=MIDGRAY, textAnchor="middle"))

    for i, r in enumerate(results):
        y = top_pad + (n - 1 - i) * row_h
        score = r.vexd_score
        red = r.exposure.suggested_reduction_pct
        col = _action_color(red)
        bar_len = max(1.0, track_w * score / 100.0)
        d.add(String(label_w - 4, y + 2, r.ticker, fontName="Helvetica", fontSize=6.5,
                     fillColor=colors.black, textAnchor="end"))
        d.add(Rect(label_w, y, track_w, row_h - 4, fillColor=LIGHT, strokeColor=None))
        d.add(Rect(label_w, y, bar_len, row_h - 4, fillColor=col, strokeColor=None))
        d.add(String(label_w + bar_len + 3, y + 2, str(score), fontName="Helvetica-Bold",
                     fontSize=6.5, fillColor=col, textAnchor="start"))
    return d


def _summary_table_section(st, results, metrics_map, weights) -> list:
    flow = [Paragraph("6. Summary Table", st["h1"]),
            HRFlowable(width="100%", thickness=0.6, color=GRID), Spacer(1, 4)]
    flow.append(Paragraph(
        "Full per-holding metrics. Cells in the Action and Trim columns are color-coded by "
        "severity (green = hold, amber = light/moderate trim, red = significant reduction or exit).",
        st["small"]))
    flow.append(Spacer(1, 4))

    has_w = bool(weights)
    header = ["Ticker"]
    if has_w:
        header.append("Wt %")
    header += ["Price", "Trend", "DD 3M", "DD 6M", "DD 12M", "Max DD",
               "Dist 200", "RS/SPY", "Vol %", "VEXD", "Action", "Trim %"]
    head_cells = [Paragraph(f"<b>{h}</b>", st["cellb"]) for h in header]
    data = [head_cells]

    for r in results:
        m = metrics_map[r.ticker]
        row = [Paragraph(f"<b>{r.ticker}</b>", st["cellb"])]
        if has_w:
            row.append(Paragraph(f"{weights.get(r.ticker, 0.0):.2f}", st["cell"]))
        row += [
            Paragraph(f"${m.trend.current_price:.2f}", st["cell"]),
            Paragraph(m.trend.trend_state, st["cell"]),
            Paragraph(f"{m.drawdown.dd_3m_pct:.1f}%", st["cell"]),
            Paragraph(f"{m.drawdown.dd_6m_pct:.1f}%", st["cell"]),
            Paragraph(f"{m.drawdown.dd_12m_pct:.1f}%", st["cell"]),
            Paragraph(f"{m.drawdown.max_dd_12m_pct:.1f}%", st["cell"]),
            Paragraph(f"{m.trend.dist_200dma_pct:.1f}%", st["cell"]),
            Paragraph(f"{m.relative_strength.excess_spy_3m:+.1f}%", st["cell"]),
            Paragraph(f"{m.volatility.vol_percentile:.0f}", st["cell"]),
            Paragraph(f"<b>{r.vexd_score}</b>", st["cellb"]),
            Paragraph(r.exposure.status, st["cell"]),
            Paragraph(f"{r.exposure.suggested_reduction_pct}%", st["cellb"]),
        ]
        data.append(row)

    if has_w:
        widths = [0.5, 0.42, 0.62, 0.92, 0.5, 0.5, 0.52, 0.55, 0.55, 0.5, 0.42, 0.42, 1.0, 0.45]
    else:
        widths = [0.55, 0.66, 0.98, 0.52, 0.52, 0.55, 0.6, 0.6, 0.55, 0.46, 1.05, 0.5]
    col_widths = [w * inch for w in widths]

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    style = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.3, GRID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ])
    trim_col = len(header) - 1
    action_col = len(header) - 2
    for i, r in enumerate(results, start=1):
        col = _action_color(r.exposure.suggested_reduction_pct)
        style.add("TEXTCOLOR", (trim_col, i), (trim_col, i), col)
        style.add("TEXTCOLOR", (action_col, i), (action_col, i), col)
    tbl.setStyle(style)
    flow.append(tbl)
    return flow


def _trim_section(st, results, weights, stats) -> list:
    flow = [Paragraph("7. Recommended Trim Percentages", st["h1"]),
            HRFlowable(width="100%", thickness=0.6, color=GRID), Spacer(1, 4)]

    actionable = sorted(
        [r for r in results if r.exposure.suggested_reduction_pct > 0],
        key=lambda r: (r.exposure.suggested_reduction_pct,
                       weights.get(r.ticker, 0.0) if weights else 0.0),
        reverse=True,
    )
    if not actionable:
        flow.append(Paragraph("No holdings currently require a reduction.", st["body"]))
        return flow

    intro = (
        f"{len(actionable)} of {stats['n']} holdings warrant a reduction. Items are ordered by "
        "trim severity, then by position weight, so the most capital-impactful actions appear first."
    )
    flow.append(Paragraph(intro, st["body"]))

    has_w = bool(weights)
    header = ["Ticker"]
    if has_w:
        header += ["Wt %", "Trim %", "Capital freed", "VEXD", "Status", "Primary risk driver"]
    else:
        header += ["Trim %", "VEXD", "Status", "Primary risk driver"]
    data = [[Paragraph(f"<b>{h}</b>", st["cellb"]) for h in header]]

    for r in actionable:
        driver = r.key_drivers[0] if r.key_drivers else ""
        row = [Paragraph(f"<b>{r.ticker}</b>", st["cellb"])]
        if has_w:
            wt = weights.get(r.ticker, 0.0)
            freed = wt * r.exposure.suggested_reduction_pct / 100.0
            row += [
                Paragraph(f"{wt:.2f}%", st["cell"]),
                Paragraph(f"{r.exposure.suggested_reduction_pct}%", st["cellb"]),
                Paragraph(f"{freed:.2f}%", st["cell"]),
                Paragraph(f"{r.vexd_score}", st["cell"]),
                Paragraph(r.exposure.status, st["cell"]),
                Paragraph(driver, st["cell"]),
            ]
        else:
            row += [
                Paragraph(f"{r.exposure.suggested_reduction_pct}%", st["cellb"]),
                Paragraph(f"{r.vexd_score}", st["cell"]),
                Paragraph(r.exposure.status, st["cell"]),
                Paragraph(driver, st["cell"]),
            ]
        data.append(row)

    if has_w:
        widths = [0.55, 0.55, 0.55, 0.85, 0.5, 1.25, 2.6]
    else:
        widths = [0.7, 0.7, 0.6, 1.5, 3.3]
    tbl = Table(data, colWidths=[w * inch for w in widths], repeatRows=1)
    style = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.3, GRID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
    ])
    trim_col = 2 if has_w else 1
    for i, r in enumerate(actionable, start=1):
        col = _action_color(r.exposure.suggested_reduction_pct)
        style.add("TEXTCOLOR", (trim_col, i), (trim_col, i), col)
    tbl.setStyle(style)
    flow.append(tbl)

    if has_w and stats["weighted"]:
        flow.append(Spacer(1, 8))
        flow.append(Paragraph(
            f"<b>Net effect:</b> executing all recommended trims raises approximately "
            f"<b>{stats['weighted']['capital_to_raise']:.1f}%</b> of total portfolio value to cash, "
            f"reducing exposure concentrated in the weakest-trend, highest-drawdown names while "
            f"leaving the strongest positions intact.", st["body"]))
    return flow


def _disclaimer_section(st) -> list:
    return [
        Spacer(1, 16),
        HRFlowable(width="100%", thickness=0.6, color=GRID),
        Paragraph("Disclaimer", st["h2"]),
        Paragraph(
            "This report is a systematic <b>risk-management overlay</b> intended for internal "
            "portfolio review. It does not forecast prices, set price targets, or offer valuation "
            "opinions, and it is not investment advice or a solicitation. All metrics derive from "
            "historical market data obtained from Yahoo Finance, which may contain errors or delays. "
            "Recommendations reflect a rules-based exposure framework and should be combined with "
            "independent judgment, position-level context, and risk limits before any action.",
            st["small"]),
    ]


def _grid_style(header: bool = False) -> TableStyle:
    style = TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.3, GRID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
    ])
    if header:
        style.add("BACKGROUND", (0, 0), (-1, 0), STEEL)
        style.add("TEXTCOLOR", (0, 0), (-1, 0), colors.white)
        style.add("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")
    return style
