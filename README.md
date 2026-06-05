# VEXD Risk Overlay Framework

A systematic portfolio risk-management tool that evaluates position deterioration using the **VEXD** framework: **V**olatility, **E**xposure, e**X**cess return (relative strength), and **D**rawdown/Trend.

This tool does **not** forecast prices or generate price targets. It focuses on trend persistence, drawdown behavior, relative strength, volatility regime, and exposure management.

## Installation

```bash
pip install -r requirements.txt
```

## Usage

Analyze the default sample portfolio (MSFT, AMZN, AMD):

```bash
python -m vexd
```

Analyze custom tickers:

```bash
python -m vexd AAPL NVDA GOOGL
```

Analyze a weighted portfolio from a CSV (`Ticker,Weight` columns):

```bash
python -m vexd --portfolio portfolio.csv
```

Generate a professional PDF report as well:

```bash
python -m vexd --portfolio portfolio.csv --pdf
```

Specify output directory:

```bash
python -m vexd MSFT AMZN AMD -o ./reports
```

## Output

The tool produces:

1. **Console** - summary table, per-ticker reports, portfolio summary
2. **Markdown report** - `reports/vexd_YYYYMMDD_HHMMSS.md`
3. **CSV summary** - `reports/vexd_YYYYMMDD_HHMMSS.csv`
4. **PDF report** (with `--pdf`) - `reports/vexd_YYYYMMDD_HHMMSS.pdf`

### Portfolio file format

```
Ticker,Weight
AMD,10.01
MSFT,3.09
...
```

When weights are supplied, the portfolio summary reports position-size-weighted
statistics (weighted average VEXD, capital flagged for action, and suggested
capital to raise to cash).

## VEXD Score

Final score (0-100) is a weighted composite:

| Component | Weight |
|-----------|--------|
| Trend | 30% |
| Drawdown | 25% |
| Relative Strength | 20% |
| Volatility | 15% |
| Market Regime | 10% |

### Exposure Rules

| VEXD Score | Status | Reduction | Target Exposure |
|------------|--------|-----------|-----------------|
| >= 85 | Strong Hold | 0% | 100% |
| 75-84 | Hold | 0-5% | 95-100% |
| 65-74 | Light Trim | 10% | 90% |
| 55-64 | Moderate Trim | 20% | 80% |
| 45-54 | Significant Trim | 35% | 65% |
| 35-44 | Aggressive Reduction | 50% | 50% |
| 25-34 | Defensive Position | 75% | 25% |
| < 25 | Exit Candidate | 100% | 0% |

## Methodology & Formula Sources

### Realized Volatility

Annualized realized volatility:

```
σ_annual = σ_daily × √252
```

Where σ_daily is the standard deviation of daily log returns over the lookback window (20 or 60 trading days). Source: [Investopedia - Volatility](https://www.investopedia.com/terms/v/volatility.asp)

### Average True Range (ATR)

Wilder's ATR uses an exponential moving average (α = 1/period) of True Range:

```
TR = max(High - Low, |High - PrevClose|, |Low - PrevClose|)
ATR = EMA(TR, period=14)
ATR% = ATR / Close × 100
```

Source: [Investopedia - Average True Range](https://www.investopedia.com/terms/a/atr.asp)

### Drawdown

```
Drawdown = (Current Price / Rolling Peak) - 1
```

Maximum drawdown over a period is the minimum drawdown value observed. Source: [Investopedia - Drawdown](https://www.investopedia.com/terms/d/drawdown.asp)

### Moving Averages

Simple Moving Average (SMA):

```
SMA_n = (1/n) × Σ Close_i
```

### Relative Strength

Excess return vs benchmark:

```
Excess Return = Stock Return - Benchmark Return
```

Relative strength percentile ranks the stock/benchmark price ratio within its trailing 1-year distribution.

## Data Source

Market data is fetched via [yfinance](https://github.com/ranaroussi/yfinance) (Yahoo Finance). No API key required.

Benchmarks: SPY (S&P 500), QQQ (Nasdaq 100), ^VIX (CBOE Volatility Index).

Sector ETFs: SPDR sector funds (XLK, XLY, XLF, etc.) resolved via ticker sector metadata.

## Project Structure

```
vexd/
├── __init__.py
├── __main__.py      # CLI entry point
├── data.py          # yfinance data fetching
├── metrics.py       # trend, drawdown, volatility, RS metrics
├── regime.py        # market regime (SPY/QQQ/VIX)
├── scoring.py       # VEXD component scores
├── exposure.py      # exposure recommendations
└── report.py        # console, Markdown, CSV output
```
