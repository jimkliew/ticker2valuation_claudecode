"""Educational DCF Valuation App.

Single-page Streamlit app: enter a US ticker, get a 5-year unlevered DCF
with editable assumptions, WACC breakdown, terminal value, and a
WACC x terminal-growth sensitivity heatmap.

Run:
    streamlit run app.py
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="DCF Valuation — Educational",
    page_icon="📈",
    layout="wide",
)

FORECAST_YEARS = 5
HISTORICAL_YEARS = 5
FIN_SECTOR_WARNING = {"Financial Services", "Real Estate"}

# yfinance field names vary — try these synonyms in order.
FIELD_SYNONYMS = {
    "revenue": ["Total Revenue", "Revenue", "Operating Revenue"],
    "ebit": ["EBIT", "Operating Income", "Normalized EBITDA"],
    "interest_expense": ["Interest Expense", "Interest Expense Non Operating"],
    "tax_provision": ["Tax Provision", "Income Tax Expense"],
    "pretax_income": ["Pretax Income", "Income Before Tax"],
    "net_income": ["Net Income", "Net Income Common Stockholders"],
    "da": [
        "Depreciation And Amortization",
        "Depreciation Amortization Depletion",
        "Reconciled Depreciation",
        "Depreciation",
    ],
    "capex": ["Capital Expenditure", "Capital Expenditures"],
    "change_wc": ["Change In Working Capital", "Changes In Working Capital"],
    "total_debt": ["Total Debt", "Long Term Debt"],
    "cash": [
        "Cash And Cash Equivalents",
        "Cash Cash Equivalents And Short Term Investments",
        "Cash And Short Term Investments",
    ],
    "current_assets": ["Current Assets", "Total Current Assets"],
    "current_liab": ["Current Liabilities", "Total Current Liabilities"],
}


# ---------------------------------------------------------------------------
# Data layer
# ---------------------------------------------------------------------------
def _lookup(df: pd.DataFrame, keys: list[str]) -> pd.Series | None:
    """Return the first matching row as a Series, or None."""
    if df is None or df.empty:
        return None
    for key in keys:
        if key in df.index:
            return df.loc[key]
    # Case-insensitive fallback
    lower_index = {str(i).lower(): i for i in df.index}
    for key in keys:
        match = lower_index.get(key.lower())
        if match is not None:
            return df.loc[match]
    return None


def _series_values(df: pd.DataFrame, field: str, n: int = HISTORICAL_YEARS) -> list[float]:
    """Extract up to n most-recent annual values for `field` as plain floats."""
    series = _lookup(df, FIELD_SYNONYMS[field])
    if series is None:
        return [float("nan")] * n
    # yfinance orders columns most-recent first — take first n, then reverse to oldest-first
    vals = series.iloc[:n].tolist()
    while len(vals) < n:
        vals.append(float("nan"))
    vals = [float(v) if v is not None and not (isinstance(v, float) and math.isnan(v)) else float("nan") for v in vals]
    return list(reversed(vals))


@dataclass
class CompanyData:
    ticker: str
    name: str
    sector: str
    price: float
    shares: float
    market_cap: float
    beta: float
    total_debt: float
    cash: float
    years: list[int]
    revenue: list[float]
    ebit: list[float]
    interest_expense: list[float]
    tax_provision: list[float]
    pretax_income: list[float]
    net_income: list[float]
    da: list[float]
    capex: list[float]
    change_wc: list[float]
    current_assets: list[float]
    current_liab: list[float]


@st.cache_data(ttl=3600, show_spinner="Fetching data from Yahoo Finance…")
def fetch_company(ticker: str) -> CompanyData | None:
    """Pull everything we need for one ticker. Returns None if ticker invalid."""
    try:
        tk = yf.Ticker(ticker)
        info = tk.info or {}
        if not info.get("symbol") and not info.get("shortName"):
            return None

        income = tk.income_stmt
        balance = tk.balance_sheet
        cashflow = tk.cashflow

        if income is None or income.empty:
            return None

        # Most-recent-first columns; take up to HISTORICAL_YEARS dates
        cols = list(income.columns[:HISTORICAL_YEARS])
        years = [int(pd.to_datetime(c).year) for c in cols]
        years = list(reversed(years))

        return CompanyData(
            ticker=ticker.upper(),
            name=info.get("longName") or info.get("shortName") or ticker.upper(),
            sector=info.get("sector") or "Unknown",
            price=float(info.get("currentPrice") or info.get("regularMarketPrice") or 0.0),
            shares=float(info.get("sharesOutstanding") or 0.0),
            market_cap=float(info.get("marketCap") or 0.0),
            beta=float(info.get("beta") or 1.0),
            total_debt=float(info.get("totalDebt") or 0.0),
            cash=float(info.get("totalCash") or 0.0),
            years=years,
            revenue=_series_values(income, "revenue"),
            ebit=_series_values(income, "ebit"),
            interest_expense=_series_values(income, "interest_expense"),
            tax_provision=_series_values(income, "tax_provision"),
            pretax_income=_series_values(income, "pretax_income"),
            net_income=_series_values(income, "net_income"),
            da=_series_values(cashflow, "da"),
            capex=_series_values(cashflow, "capex"),
            change_wc=_series_values(cashflow, "change_wc"),
            current_assets=_series_values(balance, "current_assets"),
            current_liab=_series_values(balance, "current_liab"),
        )
    except Exception as e:  # noqa: BLE001
        st.error(f"Error fetching {ticker}: {e}")
        return None


# ---------------------------------------------------------------------------
# Financial model
# ---------------------------------------------------------------------------
def _safe(x: float, default: float = 0.0) -> float:
    return default if x is None or (isinstance(x, float) and math.isnan(x)) else x


def historical_fcf_table(c: CompanyData) -> pd.DataFrame:
    """Build the historical drivers + FCFF table. Rows with no revenue data are skipped."""
    rows = []
    for i, yr in enumerate(c.years):
        rev = _safe(c.revenue[i])
        if not rev:
            continue
        ebit = _safe(c.ebit[i])
        pretax = _safe(c.pretax_income[i], ebit)
        tax = _safe(c.tax_provision[i])
        tax_rate = (tax / pretax) if pretax else 0.21
        tax_rate = max(0.0, min(tax_rate, 0.5))  # clamp to sane range
        da = _safe(c.da[i])
        # yfinance reports capex as negative; use absolute value for the outflow
        capex = abs(_safe(c.capex[i]))
        # change_wc sign convention varies — treat a positive value as a WC increase (cash use)
        delta_wc = _safe(c.change_wc[i])
        fcff = ebit * (1 - tax_rate) + da - capex - delta_wc
        prev_rev = _safe(c.revenue[i - 1]) if i > 0 else float("nan")
        growth = (rev / prev_rev - 1) if (prev_rev and not math.isnan(prev_rev)) else float("nan")
        margin = (ebit / rev) if rev else float("nan")
        rows.append(
            {
                "Year": yr,
                "Revenue": rev,
                "Rev Growth %": growth * 100 if not math.isnan(growth) else None,
                "EBIT": ebit,
                "EBIT Margin %": margin * 100 if not math.isnan(margin) else None,
                "Tax Rate %": tax_rate * 100,
                "D&A": da,
                "CapEx": capex,
                "Δ WC": delta_wc,
                "FCFF": fcff,
            }
        )
    return pd.DataFrame(rows).set_index("Year")


def historical_cagr(values: list[float]) -> float:
    """3-year CAGR from the oldest available to the most recent."""
    clean = [v for v in values if v and not math.isnan(v) and v > 0]
    if len(clean) < 2:
        return 0.05
    start, end = clean[0], clean[-1]
    n = len(clean) - 1
    try:
        return (end / start) ** (1 / n) - 1
    except (ValueError, ZeroDivisionError):
        return 0.05


def hist_mean(values: list[float]) -> float:
    clean = [v for v in values if v is not None and not math.isnan(v)]
    return sum(clean) / len(clean) if clean else 0.0


def build_forecast(
    c: CompanyData,
    hist: pd.DataFrame,
    revenue_growth: list[float],
    ebit_margin: float,
    tax_rate: float,
    da_pct: float,
    capex_pct: float,
    wc_pct: float,
) -> pd.DataFrame:
    """Project 5 years of FCFF given assumption overrides."""
    last_year = c.years[-1]
    last_rev = _safe(c.revenue[-1])
    rows = []
    rev = last_rev
    for i, g in enumerate(revenue_growth):
        rev = rev * (1 + g)
        ebit = rev * ebit_margin
        da = rev * da_pct
        capex = rev * capex_pct
        d_wc = rev * wc_pct
        fcff = ebit * (1 - tax_rate) + da - capex - d_wc
        rows.append(
            {
                "Year": last_year + i + 1,
                "Revenue": rev,
                "Rev Growth %": g * 100,
                "EBIT": ebit,
                "EBIT Margin %": ebit_margin * 100,
                "Tax Rate %": tax_rate * 100,
                "D&A": da,
                "CapEx": capex,
                "Δ WC": d_wc,
                "FCFF": fcff,
            }
        )
    return pd.DataFrame(rows).set_index("Year")


def compute_wacc(
    rf: float,
    erp: float,
    beta: float,
    cost_of_debt_pretax: float,
    tax_rate: float,
    equity_weight: float,
    debt_weight: float,
) -> dict:
    cost_of_equity = rf + beta * erp
    cost_of_debt_after_tax = cost_of_debt_pretax * (1 - tax_rate)
    wacc = equity_weight * cost_of_equity + debt_weight * cost_of_debt_after_tax
    return {
        "cost_of_equity": cost_of_equity,
        "cost_of_debt_pretax": cost_of_debt_pretax,
        "cost_of_debt_after_tax": cost_of_debt_after_tax,
        "equity_weight": equity_weight,
        "debt_weight": debt_weight,
        "wacc": wacc,
    }


def value_dcf(
    forecast_fcff: list[float],
    wacc: float,
    terminal_growth: float,
    net_debt: float,
    shares: float,
) -> dict:
    if wacc <= terminal_growth:
        return {"error": "WACC must exceed terminal growth rate."}
    # PV of explicit forecast
    pv_fcff = [fcff / (1 + wacc) ** (i + 1) for i, fcff in enumerate(forecast_fcff)]
    # Terminal value at end of year N, based on year N+1 FCFF
    tv = forecast_fcff[-1] * (1 + terminal_growth) / (wacc - terminal_growth)
    pv_tv = tv / (1 + wacc) ** len(forecast_fcff)
    ev = sum(pv_fcff) + pv_tv
    equity_value = ev - net_debt
    intrinsic_per_share = equity_value / shares if shares else float("nan")
    return {
        "pv_fcff": pv_fcff,
        "tv": tv,
        "pv_tv": pv_tv,
        "ev": ev,
        "equity_value": equity_value,
        "intrinsic_per_share": intrinsic_per_share,
    }


def sensitivity_table(
    forecast_fcff: list[float],
    net_debt: float,
    shares: float,
    base_wacc: float,
    base_g: float,
) -> tuple[np.ndarray, list[float], list[float]]:
    wacc_steps = np.round(np.arange(base_wacc - 0.02, base_wacc + 0.02001, 0.005), 4)
    g_steps = np.round(np.arange(base_g - 0.015, base_g + 0.01501, 0.005), 4)
    matrix = np.full((len(wacc_steps), len(g_steps)), np.nan)
    for i, w in enumerate(wacc_steps):
        for j, g in enumerate(g_steps):
            if w <= g:
                continue
            v = value_dcf(forecast_fcff, w, g, net_debt, shares)
            if "error" not in v:
                matrix[i, j] = v["intrinsic_per_share"]
    return matrix, wacc_steps.tolist(), g_steps.tolist()


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def fmt_money(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    sign = "-" if x < 0 else ""
    x = abs(x)
    if x >= 1e12:
        return f"{sign}${x / 1e12:.2f}T"
    if x >= 1e9:
        return f"{sign}${x / 1e9:.2f}B"
    if x >= 1e6:
        return f"{sign}${x / 1e6:.2f}M"
    if x >= 1e3:
        return f"{sign}${x / 1e3:.2f}K"
    return f"{sign}${x:.2f}"


def fmt_pct(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return f"{x * 100:.2f}%"


def fmt_money_table(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    money_cols = ["Revenue", "EBIT", "D&A", "CapEx", "Δ WC", "FCFF"]
    pct_cols = ["Rev Growth %", "EBIT Margin %", "Tax Rate %"]
    for col in money_cols:
        if col in out:
            out[col] = out[col].apply(fmt_money)
    for col in pct_cols:
        if col in out:
            out[col] = out[col].apply(lambda v: "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.1f}%")
    return out


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
st.title("📈 DCF Valuation — Educational")
st.caption(
    "Enter any US ticker to generate a 5-year unlevered DCF. All assumptions are editable. "
    "For educational use only — not investment advice."
)

# --- Ticker input ---
col1, col2 = st.columns([3, 1])
with col1:
    ticker_input = st.text_input(
        "Ticker",
        value=st.session_state.get("ticker", "AAPL"),
        key="ticker_input",
        help="US-listed stock ticker (e.g., AAPL, MSFT, JNJ, KO).",
    ).strip().upper()
with col2:
    st.write("")
    st.write("")
    load = st.button("Load", use_container_width=True)

if load or "loaded_ticker" not in st.session_state:
    st.session_state["loaded_ticker"] = ticker_input

ticker = st.session_state["loaded_ticker"]

if not ticker:
    st.info("Enter a ticker above and click Load.")
    st.stop()

data = fetch_company(ticker)
if data is None:
    st.error(f"Could not load data for **{ticker}**. Check the symbol and try again.")
    st.stop()

if data.sector in FIN_SECTOR_WARNING:
    st.warning(
        f"**{data.name}** is in **{data.sector}**. Unlevered DCF is typically not meaningful "
        "for banks, insurers, or REITs. Results shown for educational purposes only."
    )

# --- Historical computation ---
hist_df = historical_fcf_table(data)

# Defaults from historicals for the sidebar
default_growth = historical_cagr(data.revenue)
default_ebit_margin = hist_mean([e / r for e, r in zip(data.ebit, data.revenue) if r])
default_da_pct = hist_mean([d / r for d, r in zip(data.da, data.revenue) if r])
default_capex_pct = hist_mean([abs(cx) / r for cx, r in zip(data.capex, data.revenue) if r])
default_wc_pct = hist_mean([w / r for w, r in zip(data.change_wc, data.revenue) if r])
default_tax_rate = hist_mean(
    [t / p for t, p in zip(data.tax_provision, data.pretax_income) if p]
) or 0.21
default_tax_rate = max(0.0, min(default_tax_rate, 0.35))

# --- Sidebar: assumptions ---
st.sidebar.header("⚙️ Assumptions")

st.sidebar.subheader("Forecast (5y)")
uniform_growth = st.sidebar.slider(
    "Revenue growth (uniform %)",
    min_value=-10.0,
    max_value=40.0,
    value=float(round(default_growth * 100, 1)),
    step=0.5,
) / 100.0
ebit_margin = st.sidebar.slider(
    "EBIT margin (%)",
    min_value=-20.0,
    max_value=60.0,
    value=float(round(default_ebit_margin * 100, 1)),
    step=0.5,
) / 100.0
tax_rate = st.sidebar.slider(
    "Tax rate (%)",
    min_value=0.0,
    max_value=40.0,
    value=float(round(default_tax_rate * 100, 1)),
    step=0.5,
) / 100.0
da_pct = st.sidebar.slider(
    "D&A (% of revenue)",
    min_value=0.0,
    max_value=30.0,
    value=float(round(default_da_pct * 100, 1)),
    step=0.5,
) / 100.0
capex_pct = st.sidebar.slider(
    "CapEx (% of revenue)",
    min_value=0.0,
    max_value=40.0,
    value=float(round(default_capex_pct * 100, 1)),
    step=0.5,
) / 100.0
wc_pct = st.sidebar.slider(
    "Δ Working Capital (% of revenue)",
    min_value=-15.0,
    max_value=15.0,
    value=float(round(default_wc_pct * 100, 1)),
    step=0.5,
) / 100.0

st.sidebar.subheader("WACC")
rf = st.sidebar.slider("Risk-free rate (%)", 0.0, 10.0, 4.5, 0.1) / 100.0
erp = st.sidebar.slider("Equity risk premium (%)", 2.0, 10.0, 5.5, 0.1) / 100.0
beta_in = st.sidebar.number_input(
    "Beta",
    min_value=0.0,
    max_value=3.5,
    value=float(round(data.beta, 2)) if data.beta else 1.0,
    step=0.05,
)
default_cod = 0.05
if data.total_debt:
    # Use the most recent non-NaN interest expense (yfinance sometimes drops recent years)
    latest_ie = next(
        (abs(v) for v in reversed(data.interest_expense) if v and not math.isnan(v)),
        0.0,
    )
    if latest_ie > 0:
        default_cod = max(0.01, min(latest_ie / data.total_debt, 0.15))
cost_of_debt_pretax = st.sidebar.slider(
    "Pre-tax cost of debt (%)", 0.0, 15.0, float(round(default_cod * 100, 1)), 0.1
) / 100.0

st.sidebar.subheader("Terminal value")
terminal_growth = st.sidebar.slider(
    "Terminal growth rate (%)", -1.0, 5.0, 2.5, 0.1
) / 100.0

# --- Build forecast + WACC + valuation ---
growth_path = [uniform_growth] * FORECAST_YEARS
forecast_df = build_forecast(
    data, hist_df, growth_path, ebit_margin, tax_rate, da_pct, capex_pct, wc_pct
)

# Weights based on market cap and book debt
total_cap = (data.market_cap or 0) + (data.total_debt or 0)
equity_weight = (data.market_cap / total_cap) if total_cap else 1.0
debt_weight = (data.total_debt / total_cap) if total_cap else 0.0

wacc_out = compute_wacc(rf, erp, beta_in, cost_of_debt_pretax, tax_rate, equity_weight, debt_weight)
wacc = wacc_out["wacc"]

forecast_fcff = forecast_df["FCFF"].tolist()
net_debt = max(0.0, (data.total_debt or 0) - (data.cash or 0))

val = value_dcf(forecast_fcff, wacc, terminal_growth, net_debt, data.shares)

# --- Summary card ---
st.subheader(f"{data.name}  ·  {data.ticker}  ·  {data.sector}")

if "error" in val:
    st.error(val["error"])
    st.stop()

intrinsic = val["intrinsic_per_share"]
market = data.price
upside = (intrinsic / market - 1) if market else float("nan")

if math.isnan(upside):
    badge = "—"
elif upside >= 0.20:
    badge = f"🟢 +{upside * 100:.1f}% upside (Margin of Safety)"
elif upside >= -0.10:
    badge = f"🟡 {upside * 100:+.1f}% (near fair value)"
else:
    badge = f"🔴 {upside * 100:+.1f}% (overvalued vs. model)"

m1, m2, m3, m4 = st.columns(4)
m1.metric("Current Price", f"${market:,.2f}")
m2.metric("Intrinsic Value / Share", f"${intrinsic:,.2f}")
m3.metric("Upside / Downside", f"{upside * 100:+.1f}%" if not math.isnan(upside) else "—")
m4.metric("WACC", fmt_pct(wacc))
st.markdown(f"**Margin-of-safety:** {badge}")

# --- Tables ---
tab_hist, tab_forecast, tab_wacc, tab_bridge, tab_sens = st.tabs(
    ["Historical", "Forecast", "WACC", "Valuation Bridge", "Sensitivity"]
)

with tab_hist:
    st.markdown("**5-year historical financials (FCFF drivers)**")
    st.dataframe(fmt_money_table(hist_df), use_container_width=True)

with tab_forecast:
    st.markdown("**5-year forecast (driven by sidebar assumptions)**")
    st.dataframe(fmt_money_table(forecast_df), use_container_width=True)

with tab_wacc:
    st.markdown("**WACC breakdown**")
    wacc_rows = [
        ["Risk-free rate (Rf)", fmt_pct(rf)],
        ["Equity risk premium (ERP)", fmt_pct(erp)],
        ["Beta (β)", f"{beta_in:.2f}"],
        ["Cost of equity = Rf + β × ERP", fmt_pct(wacc_out["cost_of_equity"])],
        ["Pre-tax cost of debt", fmt_pct(wacc_out["cost_of_debt_pretax"])],
        ["After-tax cost of debt", fmt_pct(wacc_out["cost_of_debt_after_tax"])],
        ["Equity weight", fmt_pct(wacc_out["equity_weight"])],
        ["Debt weight", fmt_pct(wacc_out["debt_weight"])],
        ["**WACC**", f"**{fmt_pct(wacc)}**"],
    ]
    st.table(pd.DataFrame(wacc_rows, columns=["Component", "Value"]).set_index("Component"))

with tab_bridge:
    st.markdown("**From Free Cash Flow to Intrinsic Value per Share**")
    bridge = [
        ["Σ PV(FCFF years 1–5)", fmt_money(sum(val["pv_fcff"]))],
        ["+ PV(Terminal Value)", fmt_money(val["pv_tv"])],
        ["= Enterprise Value", fmt_money(val["ev"])],
        ["− Net Debt (Debt − Cash)", fmt_money(net_debt)],
        ["= Equity Value", fmt_money(val["equity_value"])],
        [f"÷ Shares Outstanding ({data.shares / 1e9:.2f}B)", ""],
        ["**= Intrinsic Value / Share**", f"**${intrinsic:,.2f}**"],
    ]
    st.table(pd.DataFrame(bridge, columns=["Step", "Value"]).set_index("Step"))
    st.caption(
        f"Terminal Value (undiscounted) = FCFF(Y6) / (WACC − g) = {fmt_money(val['tv'])}. "
        f"Discounted back {FORECAST_YEARS} years at WACC = {fmt_pct(wacc)}."
    )

with tab_sens:
    st.markdown("**Sensitivity: Intrinsic Value / Share — WACC × Terminal Growth**")
    matrix, wacc_steps, g_steps = sensitivity_table(
        forecast_fcff, net_debt, data.shares, wacc, terminal_growth
    )
    z = matrix
    text = np.where(
        np.isnan(z),
        "—",
        np.vectorize(lambda v: f"${v:,.0f}" if not math.isnan(v) else "—")(z),
    )
    # Color scale centered on current market price
    heatmap = go.Heatmap(
        z=z,
        x=[f"{g * 100:.1f}%" for g in g_steps],
        y=[f"{w * 100:.2f}%" for w in wacc_steps],
        colorscale="RdYlGn",
        zmid=market,
        text=text,
        texttemplate="%{text}",
        hovertemplate="WACC: %{y}<br>Terminal g: %{x}<br>Intrinsic: %{z:$,.2f}<extra></extra>",
        colorbar=dict(title="Intrinsic $"),
    )
    fig = go.Figure(data=heatmap)
    fig.update_layout(
        xaxis_title="Terminal growth",
        yaxis_title="WACC",
        yaxis_autorange="reversed",
        height=420,
        margin=dict(l=40, r=40, t=10, b=40),
    )
    st.plotly_chart(fig, use_container_width=True)
    st.caption(f"Green = intrinsic > current price (${market:,.2f}); red = below.")

st.markdown("---")
st.caption(
    "Educational tool only. Data via yfinance (unofficial Yahoo Finance). "
    "Simplified assumptions; not investment advice."
)
