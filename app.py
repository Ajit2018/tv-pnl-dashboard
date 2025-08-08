# app.py
import streamlit as st
import pandas as pd
import numpy as np

# ─── 1) CONFIGURE ────────────────────────────────────────────────
CSV_URL = "https://ajitpalsingh2025.pythonanywhere.com/data/TradingView_Alerts_Log.csv"
REFRESH_SEC = 5

st.set_page_config(
    page_title="TradingView PnL Dashboard",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── 2) UTILS ────────────────────────────────────────────────────

@st.cache_data(ttl=REFRESH_SEC)
def load_raw() -> pd.DataFrame:
    # load the two-column CSV: [AlertTime, RawDesc]
    df = pd.read_csv(
        CSV_URL,
        names=["AlertTime", "RawDesc"],
        header=0,
        parse_dates=["AlertTime"],
        dtype={"RawDesc": str},
    )
    # drop placeholder rows
    df = df[df.RawDesc != "{{strategy.order.alert_message}}"].copy()
    return df

@st.cache_data(ttl=REFRESH_SEC)
def build_trades(raw: pd.DataFrame) -> pd.DataFrame:
    # split the RawDesc into parts
    parts = raw["RawDesc"].str.split(",", expand=True)
    parts.columns = ["Action", "Symbol", "Price", "Quantity", "RawTs", "CorrelationID"]
    parts["Price"]    = pd.to_numeric(parts["Price"], errors="coerce")
    parts["Quantity"] = pd.to_numeric(parts["Quantity"], errors="coerce")
    parts["Action"]   = parts["Action"].astype(str)
    parts["Symbol"]   = parts["Symbol"].astype(str)
    parts["RawTs"]    = parts["RawTs"].astype(str)

    # attach AlertTime
    R = raw[["AlertTime"]].join(parts)

    # only keep ENTRY_* or EXIT_*
    R = R[R["Action"].str.startswith(("ENTRY", "EXIT"))].reset_index(drop=True)

    # sort and assign a per-symbol running TradeID
    R = R.sort_values(["Symbol","AlertTime"]).reset_index(drop=True)
    R["Side"] = np.where(R["Action"].str.endswith("LONG"), +1, -1)
    R["isEntry"] = R["Action"].str.startswith("ENTRY")
    R["TradeID"] = (
        R.groupby("Symbol")["isEntry"]
         .cumsum()  # count the entries
    ).astype(int)

    # drop any EXIT that has no matching ENTRY before it, and drop trailing ENTRYs
    # build a set of (Symbol,TradeID) that actually have an EXIT
    exits = set(R.loc[R["Action"].str.startswith("EXIT"), ["Symbol","TradeID"]].itertuples(index=False, name=None))
    R = R[R.apply(lambda row: (row.Symbol, row.TradeID) in exits, axis=1)]

    # now we know every TradeID for each symbol has exactly one ENTRY row and one EXIT row
    # pivot them into a single row per trade:
    entries = R[R.isEntry].set_index(["Symbol","TradeID"])
    exits   = R[~R.isEntry].set_index(["Symbol","TradeID"])

    T = pd.DataFrame({
      "EntryTime":  entries["AlertTime"],
      "EntryPrice": entries["Price"],
      "ExitTime":   exits["AlertTime"],
      "ExitPrice":  exits["Price"],
      "Quantity":   entries["Quantity"],
      "Side":       entries["Side"],
    })

    # compute PnL
    T["PnL"] = (T["ExitPrice"] - T["EntryPrice"]) * T["Quantity"] * T["Side"]
    T["CumuPnL"] = T.groupby("Symbol")["PnL"].cumsum()

    # global index and symbol filter
    T = T.reset_index().sort_values("EntryTime")
    return T

# ─── 3) UI ────────────────────────────────────────────────────────

st.title("📈 TradingView PnL Dashboard")

# trigger a periodic rerun
st_autorefresh = st.sidebar.checkbox("Auto-refresh every %d s" % REFRESH_SEC, value=True)

raw  = load_raw()
trds = build_trades(raw)

# sidebar filter
all_syms = sorted(trds["Symbol"].unique())
sel = st.sidebar.multiselect("Filter symbol", ["<all>"]+all_syms, default=["<all>"])
if "<all>" not in sel:
    trds = trds[trds["Symbol"].isin(sel)]

# top-line stats
col1, col2, col3, col4 = st.columns(4)
col1.metric("Trades",         f"{len(trds):,}")
col2.metric("Total PnL",      f"${trds['PnL'].sum():,.2f}")
pf = (trds.loc[trds.PnL>0, "PnL"].sum() /
      trds.loc[trds.PnL<0, "PnL"].abs().sum()
      if (trds.PnL<0).any() else np.nan)
col3.metric("Profit Factor",   f"{pf:.2f}")
wr = (trds["PnL"]>0).mean()*100
col4.metric("Win Rate",        f"{wr:.1f}%")

# PnL over time chart
st.subheader("Cumulative PnL over Time")
chart_data = trds.set_index("EntryTime")["CumuPnL"]
st.line_chart(chart_data)

# trades table
st.subheader("Recent Closed Trades")
st.dataframe(
    trds[["Symbol","TradeID","EntryTime","EntryPrice","ExitPrice","Quantity","PnL","CumuPnL"]],
    use_container_width=True,
    height=300,
)

st.caption("↻ Data auto-refreshes; orphan ENTRY/EXIT pairs dropped automatically.")

