# app.py

import streamlit as st
import pandas as pd
import numpy as np

# ─── 1) CONFIG ────────────────────────────────────────────────────────────────

CSV_URL = "https://ajitpalsingh2025.pythonanywhere.com/data/TradingView_Alerts_Log.csv"

# Define your markets
NIFTY50   = { "ADANIENT","ADANIPORTS","APOLLOHOSP","BAJAJ_AUTO","BAJAJFINSV","BHARTIARTL",
              "BPCL","BRITANNIA","CIPLA","COALINDIA","DIVISLAB","DRREDDY","EICHERMOT",
              "HCLTECH","HDFC","HDFCBANK","HEROMOTOCO","HINDALCO","HINDUNILVR","ICICIBANK",
              "INDUSINDBK","INFY","ITC","JSWSTEEL","KOTAKBANK","LT","LTIM","M&M","MARUTI",
              "NESTLEIND","NTPC","ONGC","POWERGRID","RELIANCE","SBIN","SUNPHARMA","TATACHEM",
              "TATAMOTORS","TATASTEEL","TECHM","TITAN","ULTRACEMCO","UPL","WIPRO" }

US_STOCKS = { "AAPL","AMGN","AMZN","AXP","BA","CAT","CRM","CSCO","CVX","DIS","DOW","GS",
              "HD","HON","IBM","INTC","JNJ","JPM","KO","MCD","MSFT","NKE","NVDA","TRV",
              "UNH","V","WMT","XOM","GOOGL","META" }

CRYPTO    = { "BTCUSD","ETHUSD","XRPUSD","LINKUSD","SOLUSD","DOTUSD","DOGEUSD","ADAUSD",
              "BATUSD","UNIUSD","MKRUSD","YFIUSD","XLMUSD","ATOMUSD","AVAXUSD","FILUSD" }

FOREX     = { "AUDCAD","AUDCHF","AUDJPY","AUDNZD","AUDUSD","CADCHF","CADJPY","CHFJPY",
              "EURAUD","EURCAD","EURCHF","EURGBP","EURJPY","EURNZD","EURUSD","GBPCHF",
              "GBPJPY","GBPUSD","NZDCAD","NZDCHF","NZDJPY","NZDUSD","USDCAD","USDCHF",
              "USDJPY" }

# Build a reverse lookup
SYMBOL_TO_MARKET = { s: "NIFTY50"   for s in NIFTY50   }
SYMBOL_TO_MARKET.update({ s: "US_STOCKS" for s in US_STOCKS })
SYMBOL_TO_MARKET.update({ s: "CRYPTO"    for s in CRYPTO    })
SYMBOL_TO_MARKET.update({ s: "FOREX"     for s in FOREX     })

DEFAULT_INVEST = {
    "NIFTY50":   100000.0,
    "US_STOCKS":  1000.0,
    "CRYPTO":     1000.0,
    "FOREX":      1000.0,
}

# ─── 2) SIDEBAR CONTROLS ──────────────────────────────────────────────────────

st.sidebar.title("⚙️ Settings")

# Market filter
markets = list(DEFAULT_INVEST.keys())
sel_markets = st.sidebar.multiselect("Market", markets, default=markets)

# Investment per market
invest = {}
for m in markets:
    invest[m] = st.sidebar.number_input(
        f"Invest per {m}",
        min_value=0.0,
        value=DEFAULT_INVEST[m],
        step=100.0,
        format="%.0f"
    )

# Auto-refresh toggle
autorefresh = st.sidebar.checkbox("Auto-refresh every 5 s", value=True)

# ─── 3) DATA LOADING & CACHE ──────────────────────────────────────────────────

@st.cache_data(ttl=5)
def load_alerts(csv_url):
    df = pd.read_csv(
        csv_url,
        names=["AlertTime","RawDesc"],
        header=0,
        parse_dates=["AlertTime"],
    )
    # drop the placeholder rows
    df = df[df["RawDesc"] != "{{strategy.order.alert_message}}"]
    # split out Action & Symbol
    parts = df["RawDesc"].str.split(",", expand=True)
    df["Action"]   = parts[0]
    df["Symbol"]   = parts[1]
    return df

@st.cache_data(ttl=5)
def build_trades(df):
    df = df.sort_values(["Symbol","AlertTime"]).reset_index(drop=True)
    records = []
    open_count = {}
    cur_tid    = {}

    # 1) assign TradeID only when we see ENTRY or matching EXIT
    for _, row in df.iterrows():
        s = row.Symbol
        a = row.Action

        if s not in open_count:
            open_count[s] = 0
            cur_tid[s]    = 0

        # ENTRY starts a new trade
        if a.startswith("ENTRY"):
            open_count[s] += 1
            cur_tid[s]    += 1
            records.append({**row, "TradeID": cur_tid[s]})

        # EXIT pairs with the current open trade
        elif a.startswith("EXIT") and open_count[s] > 0:
            open_count[s] -= 1
            records.append({**row, "TradeID": cur_tid[s]})

    trades = pd.DataFrame(records)

    # 2) keep only those trades with exactly 1 ENTRY + 1 EXIT
    grp = trades.groupby(["Symbol","TradeID"])["Action"].agg(list).reset_index()
    good = grp[
        grp["Action"].apply(lambda L: sum(x.startswith("ENTRY") for x in L)==1
                                   and sum(x.startswith("EXIT")  for x in L)==1)
    ][["Symbol","TradeID"]]
    trades = trades.merge(good, on=["Symbol","TradeID"], how="inner")

    # 3) pivot ENTRY vs EXIT
    entries = trades[trades.Action.str.startswith("ENTRY")].copy()
    exits   = trades[trades.Action.str.startswith("EXIT")].copy()

    entries = entries.rename(columns={
        "AlertTime":"EntryTime",
        "RawDesc":  "RawEntry"
    })[["Symbol","TradeID","EntryTime","RawEntry"]]

    exits   = exits.rename(columns={
        "AlertTime":"ExitTime",
        "RawDesc":  "RawExit"
    })[["Symbol","TradeID","ExitTime","RawExit"]]

    df = pd.merge(entries, exits, on=["Symbol","TradeID"], how="inner")

    # 4) parse prices
    df["EntryPrice"] = df["RawEntry"].str.split(",").str[2].astype(float)
    df["ExitPrice"]  = df["RawExit"].str.split(",").str[2].astype(float)

    # 5) determine long vs short
    df["Side"] = np.where(df["RawEntry"].str.startswith("ENTRY_LONG"), +1, -1)

    return df

# ─── 4) MAIN ──────────────────────────────────────────────────────────────────

# 4a) load raw alerts
raw = load_alerts(CSV_URL)

# 4b) build closed trades
trades = build_trades(raw)

# 4c) classify market & filter
trades["Market"] = trades["Symbol"].map(lambda s: SYMBOL_TO_MARKET.get(s, "OTHER"))
trades = trades[trades["Market"].isin(sel_markets)]

# 4d) compute quantity based on user investment
trades["InvestAmt"] = trades["Market"].map(lambda m: invest[m])
trades["Quantity"]  = (trades["InvestAmt"] / trades["EntryPrice"]).round(6)

# 4e) compute PnL
trades["PnL"]       = (trades["ExitPrice"] - trades["EntryPrice"]) * trades["Quantity"] * trades["Side"]
trades["CumuPnL"]   = trades["PnL"].cumsum()

# ─── 5) METRICS & CHARTS ───────────────────────────────────────────────────────

st.title("🚀 TradingView PnL Dashboard")

# Top‐line stats
st.metric("Trades", len(trades))
st.metric("Total PnL", f"${trades['PnL'].sum():,.2f}")
st.metric("Profit Factor",
          f"{trades[trades.PnL>0]['PnL'].sum()/abs(trades[trades.PnL<0]['PnL'].sum()):.2f}")
st.metric("Win Rate",
          f"{(trades.PnL>0).mean()*100:.1f}%")

# Cumulative PnL line chart
st.subheader("Cumulative PnL Over Time")
st.line_chart(trades.set_index("ExitTime")["CumuPnL"])

# Recent closed trades table
st.subheader("Recent Closed Trades")
st.dataframe(
    trades
      .sort_values("ExitTime", ascending=False)
      .loc[:, ["Symbol","TradeID","EntryTime","ExitTime","EntryPrice","ExitPrice","Quantity","PnL","CumuPnL"]],
    height=400,
)

# auto‐refresh
if autorefresh:
    st.experimental_rerun()

