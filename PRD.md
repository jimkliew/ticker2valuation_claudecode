# Product Requirements Document — Educational DCF Valuation App

**Version:** 1.0
**Date:** 2026-04-17
**Owner:** jim@sokat.com
**Status:** Draft for review

---

## 1. Overview

A single-page web application that takes a US stock ticker as input and produces a complete 5-year Discounted Cash Flow (DCF) valuation — including historical free cash flow, 5-year forecast, WACC calculation, terminal value, and intrinsic value per share compared against the current market price.

The product is designed as a teaching tool for **MBA students** learning corporate valuation. Every assumption is visible, editable, and labeled so the user can see exactly how each input propagates to the final intrinsic value. The app emphasizes transparency and pedagogical clarity over professional-grade modeling rigor.

**Core value proposition:** enter any US ticker → see a full, editable DCF in under 5 seconds, so students can focus on learning how assumptions drive valuation rather than wrangling spreadsheets.

---

## 2. Goals & Non-Goals

### Goals (v1)
- **Educational clarity** — every formula, driver, and assumption is visible and labeled
- **Speed** — initial valuation renders in under 5 seconds; assumption tweaks recalc in under 500ms
- **Editable assumptions** — students can override every default to explore sensitivity
- **Single-ticker workflow** — one ticker at a time, changed via a single input box
- **Single page** — all output visible on one scrollable page, no navigation
- **Zero-setup for the end user** — accessed via browser, no install, no login

### Non-Goals (v1)
- Non-US tickers / multi-currency / FX handling
- Portfolio or watchlist features
- Real-time / streaming price updates (end-of-day is fine)
- User accounts, authentication, or saved valuations
- Mobile-first responsive design (desktop-first; mobile is best-effort)
- Relative valuation (comparables, trading multiples)
- Levered DCF (FCFE), dividend discount model, Monte Carlo
- Scenario presets (bull/base/bear)

---

## 3. Target User

**Primary persona:** MBA student in a corporate finance or valuation course.
- Understands accounting fundamentals (income statement, balance sheet, cash flow)
- Has seen DCF in lecture/textbook; may not have built one from scratch
- Wants to explore how WACC, growth rate, and terminal value assumptions affect intrinsic value
- Will run the app locally or via a shared URL

**Secondary persona:** finance instructors demoing DCF mechanics in class.

---

## 4. User Stories

| ID   | Story                                                                                                  |
|------|--------------------------------------------------------------------------------------------------------|
| US-1 | As a student, I enter a ticker (e.g., `AAPL`) and see a full DCF valuation within 5 seconds.           |
| US-2 | As a student, I change the ticker in one input box and the entire model refreshes for the new company. |
| US-3 | As a student, I adjust the terminal growth rate and WACC and see intrinsic value recalculate live.     |
| US-4 | As a student, I compare intrinsic value per share against current market price and see upside/downside. |
| US-5 | As a student, I view a 2D sensitivity table (WACC × terminal growth) to see valuation ranges.          |
| US-6 | As a student, I see 5 years of historical FCF alongside my 5-year forecast to ground my assumptions.   |

---

## 5. Functional Requirements

### 5.1 Data Ingestion
- **Source:** `yfinance` (unofficial Yahoo Finance Python library)
- **Fields required per ticker:**
  - Company name, sector, industry
  - Current price, shares outstanding, market cap
  - Beta (5Y monthly)
  - Income statement (5y annual): Revenue, EBIT, Interest Expense, Tax Expense, Net Income, D&A
  - Balance sheet (5y annual): Total Debt, Cash & Equivalents, Current Assets, Current Liabilities
  - Cash flow statement (5y annual): CapEx, Change in Working Capital
- **Error handling:**
  - Invalid ticker → friendly message: "Ticker not found. Try another US symbol."
  - Missing field → display "N/A" for that line item; use fallback or warn user if it breaks the model
  - API timeout → retry once; if still failing, surface the error clearly

### 5.2 Historical FCF Calculation
- **Formula (FCFF):** `EBIT × (1 − tax rate) + D&A − CapEx − ΔWorking Capital`
- Compute for each of the last 5 fiscal years
- Display in a historical financials table with drivers: Revenue, Revenue Growth %, EBIT, EBIT Margin %, Tax Rate %, D&A, CapEx, ΔWC, FCFF

### 5.3 5-Year Forecast
Forecast drivers and defaults:
| Driver              | Default                                 | Editable |
|---------------------|-----------------------------------------|----------|
| Revenue growth      | 3-year historical CAGR (per year)       | Yes, per-year override |
| EBIT margin         | 3-year historical average               | Yes, per-year override |
| Tax rate            | 21% (US federal statutory)              | Yes       |
| D&A (% of revenue)  | Historical average                      | Yes       |
| CapEx (% of revenue)| Historical average                      | Yes       |
| ΔWC (% of revenue)  | Historical average                      | Yes       |

### 5.4 WACC Calculation
- **Cost of Equity (CAPM):** `Rf + β × ERP`
  - Rf (risk-free rate): default **4.5%** (10Y US Treasury — user-editable, will become a config value)
  - β: from yfinance
  - ERP (equity risk premium): default **5.5%** — user-editable
- **Cost of Debt:** `(Interest Expense / Total Debt) × (1 − tax rate)`
- **Weights:**
  - Equity weight: market cap / (market cap + total debt)
  - Debt weight: total debt / (market cap + total debt)
- **WACC:** `We × Re + Wd × Rd(1−T)`
- Every input and the final WACC displayed; all inputs editable

### 5.5 Terminal Value
- **Primary method — Gordon Growth:** `TV = FCF(year 6) / (WACC − g)`
  - Default terminal growth rate **g = 2.5%** (≈ long-run US GDP growth), editable
- **Secondary method — Exit Multiple (display only, not used in primary valuation):** `TV = EV/EBITDA (current) × Year 5 EBITDA`
- Discount TV to present value at WACC

### 5.6 Valuation Output
- Enterprise Value (EV) = Σ PV(FCF years 1–5) + PV(Terminal Value)
- Equity Value = EV − Total Debt + Cash
- **Intrinsic Value per Share** = Equity Value / Shares Outstanding
- **Upside/Downside %** = (Intrinsic − Market) / Market
- **Margin of Safety indicator**:
  - Green ≥ +20% upside
  - Yellow −10% to +20%
  - Red < −10%

### 5.7 Sensitivity Analysis
- 2D heatmap table: **WACC (±2% in 0.5% steps)** × **Terminal Growth (±1.5% in 0.5% steps)**
- Each cell shows intrinsic value per share
- Color-coded relative to current market price (green = upside, red = downside)

---

## 6. Non-Functional Requirements

| Requirement       | Target                                                             |
|-------------------|--------------------------------------------------------------------|
| Cold-load speed   | < 5 seconds from ticker entry to full valuation displayed          |
| Assumption recalc | < 500ms after any input change                                     |
| Caching           | yfinance responses cached per-ticker per-session (`@st.cache_data`)|
| Reliability       | Graceful degradation when a yfinance field is missing              |
| Simplicity        | Single Python file, runnable via `streamlit run app.py`            |
| Browser support   | Modern Chrome, Safari, Firefox (desktop)                           |

---

## 7. UX / Layout

Single scrollable page, top-to-bottom:

1. **Header** — App title + ticker input box + "Load" button
2. **Summary card** — Company name, sector, current price, intrinsic value, upside % (with color-coded margin-of-safety badge)
3. **Assumptions panel** — Collapsible expander (or sidebar) containing every editable input organized by section (Forecast, WACC, Terminal)
4. **Historical Financials** — 5-year table with revenue, margins, FCF drivers
5. **5-Year Forecast** — Table showing projected revenue, EBIT, FCF
6. **WACC Breakdown** — Card showing Re, Rd, weights, final WACC
7. **Valuation Bridge** — Waterfall: Σ PV(FCF) → + PV(TV) → = EV → − Net Debt → = Equity Value → ÷ Shares → = Intrinsic Value
8. **Sensitivity Heatmap** — WACC × terminal growth, color-coded vs. market price

---

## 8. Tech Stack & Architecture

| Layer         | Choice                      | Why                                                       |
|---------------|-----------------------------|-----------------------------------------------------------|
| Framework     | **Streamlit**               | Native Python, single-file, live reactive on input change |
| Data          | `yfinance`                  | Free, no API key, pulls the fields we need                |
| Compute       | `pandas`, `numpy`           | Standard for financial modeling                           |
| Visualization | Streamlit native + `plotly` | Heatmap + interactive tables                              |
| Language      | Python 3.11+                | Compatible with all of the above                          |

**Rationale for Streamlit over Next.js/React + FastAPI:** Streamlit gives us a single file, live reactivity, and zero frontend plumbing. Next.js + FastAPI would be more polished but is overkill for the MVP's single-ticker single-page scope and would slow down iteration during the educational build.

**Deployment (future, out of v1 scope):** Streamlit Community Cloud (free) or local via `streamlit run`.

**Project layout:**
```
assignment4.old/
├── PRD.md              # this document
├── app.py              # single Streamlit app (all UI + model)
├── requirements.txt    # streamlit, yfinance, pandas, numpy, plotly
└── README.md           # setup + run instructions
```

---

## 9. Success Criteria (v1 "Done")

The v1 is considered complete when **all** of the following are true:

1. User can enter a US ticker (e.g., `AAPL`, `MSFT`, `JNJ`, `KO`) and receive a full DCF valuation
2. The ticker is changeable via a single input box without page reload
3. At least one assumption (terminal growth rate) is editable and triggers live recalculation of intrinsic value
4. Intrinsic value per share vs. current market price is clearly displayed on screen
5. The app runs locally via `streamlit run app.py` with a single `pip install -r requirements.txt`

---

## 10. Known Limitations & Risks

- **yfinance reliability:** unofficial library, can break if Yahoo changes its endpoints. Mitigation: pin version, handle exceptions gracefully.
- **Financial-sector companies:** banks, insurers, REITs have non-standard cash flow structures where FCFF is not meaningful. Mitigation: display a warning banner when sector ∈ {Financial Services, Real Estate}.
- **Simplified modeling:** tax rate, working capital, and cost of debt are simpler than professional models. This is intentional for educational clarity and will be documented in-app.
- **Static risk-free rate:** v1 uses a hardcoded default (4.5%) rather than live Treasury yield. User can override manually.
- **Forecast quality:** default growth rates are naive (historical CAGR) and will produce unrealistic projections for high-growth or cyclical companies. The app is a learning tool, not an investment recommendation — disclaimer shown in UI.

---

## 11. Out of Scope — Future Work

- Non-US equities, multi-currency, FX adjustments
- Live risk-free rate (FRED API) and live equity risk premium
- Comparables / multiples-based valuation
- Monte Carlo simulation for probabilistic intrinsic value
- Save/share valuations; user accounts
- Mobile-responsive design
- Scenario manager (bull/base/bear presets)
- FCFE / levered DCF variant
- Export to Excel / PDF
- Multi-ticker comparison view

---

## 12. Disclaimer

This tool is built for **educational purposes only** and does not constitute investment advice. Outputs are based on simplified assumptions and unofficial data sources and should not be used to make real investment decisions.
