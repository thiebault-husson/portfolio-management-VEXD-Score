"""CLI entry point for VEXD Risk Overlay Framework."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from vexd.data import DEFAULT_TICKERS, fetch_market_data
from vexd.metrics import compute_ticker_metrics
from vexd.regime import compute_market_regime
from vexd.report import print_console_report
from vexd.scoring import compute_vexd


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="VEXD Risk Overlay Framework - systematic portfolio risk management",
    )
    parser.add_argument(
        "tickers",
        nargs="*",
        default=DEFAULT_TICKERS,
        help=f"Ticker symbols to analyze (default: {' '.join(DEFAULT_TICKERS)})",
    )
    parser.add_argument(
        "-p", "--portfolio",
        default=None,
        help="Path to a CSV with 'Ticker,Weight' columns. Overrides positional tickers.",
    )
    parser.add_argument(
        "-o", "--output",
        default="reports",
        help="Output directory for Markdown and CSV reports (default: reports)",
    )
    parser.add_argument(
        "--pdf",
        action="store_true",
        help="Also generate a professional PDF report (requires reportlab)",
    )
    return parser.parse_args(argv)


def load_portfolio_file(path: str) -> tuple[list[str], dict[str, float]]:
    """Read tickers and weights from a CSV with Ticker[,Weight] columns."""
    tickers: list[str] = []
    weights: dict[str, float] = {}
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields = {(name or "").strip().lower(): name for name in (reader.fieldnames or [])}
        ticker_col = fields.get("ticker")
        weight_col = fields.get("weight") or fields.get("w%") or fields.get("weight%")
        if ticker_col is None:
            raise ValueError("Portfolio CSV must have a 'Ticker' column.")
        for raw in reader:
            symbol = (raw.get(ticker_col) or "").strip().upper()
            if not symbol:
                continue
            tickers.append(symbol)
            if weight_col is not None:
                value = (raw.get(weight_col) or "").strip().replace("%", "")
                try:
                    weights[symbol] = float(value)
                except ValueError:
                    weights[symbol] = 0.0
    return tickers, weights


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    weights: dict[str, float] = {}
    if args.portfolio:
        tickers, weights = load_portfolio_file(args.portfolio)
        print(f"Loaded {len(tickers)} holdings from {args.portfolio}")
    else:
        tickers = [t.upper() for t in args.tickers]

    print(f"Fetching market data for: {', '.join(tickers)}")
    data = fetch_market_data(tickers)

    # Validate benchmarks
    required = ["SPY", "QQQ", "^VIX"]
    for sym in required:
        if sym not in data.benchmarks:
            print(f"ERROR: Failed to fetch benchmark {sym}", file=sys.stderr)
            if sym in data.errors:
                print(f"  {data.errors[sym]}", file=sys.stderr)
            return 1

    spy_close = data.benchmarks["SPY"]["Close"]
    qqq_close = data.benchmarks["QQQ"]["Close"]
    vix_close = data.benchmarks["^VIX"]["Close"]
    regime = compute_market_regime(spy_close, qqq_close, vix_close)

    results = []
    metrics_map = {}

    for ticker in tickers:
        if ticker not in data.prices:
            print(f"WARNING: Skipping {ticker} - {data.errors.get(ticker, 'no data')}", file=sys.stderr)
            continue

        sector_etf = data.sector_etfs.get(ticker, "SPY")
        sector_ohlcv = data.prices.get(sector_etf, data.benchmarks["SPY"])

        metrics = compute_ticker_metrics(
            ticker,
            data.prices[ticker],
            data.benchmarks["SPY"],
            sector_ohlcv,
        )
        result = compute_vexd(metrics, regime)
        results.append(result)
        metrics_map[ticker] = metrics

    if not results:
        print("ERROR: No tickers could be analyzed.", file=sys.stderr)
        return 1

    md_path, _ = print_console_report(
        results, metrics_map, regime, Path(args.output), weights=weights or None
    )

    if args.pdf:
        from vexd.pdf_report import generate_pdf_report
        pdf_path = md_path.with_suffix(".pdf")
        generate_pdf_report(
            results, metrics_map, regime, pdf_path, weights=weights or None
        )
        print(f"PDF report saved: {pdf_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
