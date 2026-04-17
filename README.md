# DCF Valuation — Educational

A single-page Streamlit app that runs a 5-year unlevered DCF on any US stock.
Built for MBA students learning corporate valuation.

## What it does

1. Enter a US ticker (e.g., `AAPL`, `MSFT`, `JNJ`).
2. The app pulls 5 years of historical financials from Yahoo Finance (via `yfinance`).
3. It computes historical FCFF, builds a 5-year forecast from defaults, and calculates WACC.
4. A Gordon-Growth terminal value is discounted back, giving you Enterprise Value → Equity Value → Intrinsic Value per Share.
5. Every assumption (growth, EBIT margin, WACC inputs, terminal growth) is editable in the sidebar — the model recalculates live.
6. A WACC × terminal-growth sensitivity heatmap shows how the intrinsic value responds.

## Setup

```bash
pip install -r requirements.txt
```

## Run

```bash
streamlit run app.py
```

The app opens in your browser at http://localhost:8501.

## Changing the ticker

Type a new ticker in the input box at the top of the page and click **Load**. All tables, WACC, and sensitivity recompute for the new company.

## Scope (v1)

- **US tickers only.** Non-US listings may work but are not officially supported.
- **Financial-sector companies** (banks, insurers, REITs) will show a warning — unlevered DCF is not meaningful for them.
- **Defaults are naive** (historical CAGR, historical-average margins). Override them in the sidebar to reflect your own thesis.

## Disclaimer

Educational tool only. Data via `yfinance` (unofficial). Not investment advice.

See `PRD.md` for the full product specification.
