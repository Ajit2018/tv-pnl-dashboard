import streamlit as st
import pandas as pd
import numpy as np

@st.cache_data(ttl=10)
def load_raw_log(csv_url):
    df = pd.read_csv(csv_url, names=["AlertTime","RawDesc"], header=0, parse_dates=["AlertTime"])
    df = df[df.RawDesc != "{{strategy.order.alert_message}}"].reset_index(drop=True)
    parts = df.RawDesc.str.split(",", expand=True)
    parts.columns = ["Action","Symbol","Price","Quantity","RawTs","CorrelationID"]
    parts.Price    = pd.to_numeric(parts.Price,   errors="coerce")
    parts.Quantity = pd.to_numeric(parts.Quantity,errors="coerce")
    return pd.concat([df, parts], axis=1).drop(columns=["RawDesc"])

@st.cache_data(ttl=10)
def build_trades(df):
    out = []
    for sym, g in df.sort_values(["Symbol","AlertTime"]).groupby("Symbol"):
        open_cnt, tid = 0, 0
        for _, row in g.iterrows():
            a = row.Action
            if a.startswith("ENTRY"):
                open_cnt+=1; tid+=1; out.append({**row, "TradeID":tid})
            elif a.startswith("EXIT") and open_cnt>0:
                out.append({**row, "TradeID":tid}); open_cnt-=1
    trades = pd.DataFrame(out)
    E = trades[trades.Action.str.startswith("ENTRY")].set_index(["Symbol","TradeID"])
    X = trades[trades.Action.str.startswith("EXIT") ].set_index(["Symbol","TradeID"])
    R = (E[["AlertTime","Price","Quantity"]]
         .rename(columns={"AlertTime":"EntryTime","Price":"EntryPrice"})
         .join(
           X[["AlertTime","Price"]]
            .rename(columns={"AlertTime":"ExitTime","Price":"ExitPrice"})
         ).reset_index())
    R["Side"]   = np.where(R.Action.str.endswith("LONG"),+1,-1)
    R["PnL"]    = (R.ExitPrice-R.EntryPrice)*R.Quantity*R.Side
    R = R.sort_values("ExitTime")
    R["CumuPnL"]=R.groupby("Symbol").PnL.cumsum()
    return R

st.set_page_config(page_title="TV Analytics", layout="wide")
st.title("📈 TradingView PnL Dashboard")

CSV_URL = st.secrets.get("CSV_URL", "") or st.text_input(
    "Raw CSV URL",
    value="https://ajitpalsingh0522.pythonanywhere.com/data/TradingView_Alerts_Log.csv"
)
if not CSV_URL:
    st.warning("Enter your CSV_URL above.")
    st.stop()

raw = load_raw_log(CSV_URL)
tr  = build_trades(raw)

symbol = st.sidebar.selectbox("Filter by symbol", ["ALL"]+sorted(tr.Symbol.unique()))
if symbol!="ALL":
    tr = tr[tr.Symbol==symbol]

c1,c2,c3,c4 = st.columns(4)
c1.metric("Trades",     len(tr))
c2.metric("Total PnL",   f"${tr.PnL.sum():,.2f}")
pf = tr.PnL[tr.PnL>0].sum()/(-tr.PnL[tr.PnL<0].sum()) if (tr.PnL<0).any() else np.nan
c3.metric("Profit Factor", f"{pf:.2f}")
wr = (tr.PnL>0).mean() if len(tr)>0 else np.nan
c4.metric("Win Rate",    f"{wr:.0%}")

st.subheader("Cumulative PnL")
st.line_chart(tr.set_index("ExitTime").CumuPnL)

st.subheader("PnL by Trade")
st.bar_chart(tr.set_index("ExitTime").PnL)

st.subheader("Recent trades")
st.dataframe(
  tr[["Symbol","TradeID","EntryTime","EntryPrice",
      "ExitTime","ExitPrice","Quantity","PnL","CumuPnL"]]
  .sort_values("ExitTime", ascending=False),
  use_container_width=True
)
