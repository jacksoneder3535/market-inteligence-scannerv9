"""Broad market decline screening. Public sources, rotating batches."""
import time
import requests
import pandas as pd
import streamlit as st
import yfinance as yf

@st.cache_data(ttl=86400,show_spinner=False)
def universe():
    symbols=set()
    for file in ("nasdaqlisted.txt","otherlisted.txt"):
        r=requests.get("https://www.nasdaqtrader.com/dynamic/SymDir/"+file,timeout=20)
        r.raise_for_status()
        from io import StringIO
        f=pd.read_csv(StringIO(r.text),sep="|")
        col="Symbol" if file=="nasdaqlisted.txt" else "ACT Symbol"
        f=f[f["Test Issue"]=="N"]
        if "ETF" in f: f=f[f["ETF"]=="N"]
        symbols.update(str(x).replace(".","-") for x in f[col].dropna() if str(x).isalnum() or "." in str(x))
    return sorted(symbols)

def stock_batch(symbols):
    data=yf.download(symbols,period="6mo",interval="1d",auto_adjust=True,group_by="ticker",threads=4,progress=False,timeout=12)
    rows=[]
    for ticker in symbols:
        try:
            h=data[ticker] if isinstance(data.columns,pd.MultiIndex) else data
            c=h.Close.dropna()
            if len(c)<2: continue
            row={"Asset":ticker,"Name":ticker,"Market":"Stock","Price":float(c.iloc[-1]),"Data date":str(c.index[-1]),"Checked":pd.Timestamp.now(tz="UTC").isoformat()}
            for days,n in [(1,1),(7,5),(30,21),(90,63)]:
                row[f"{days}d %"]=float((c.iloc[-1]/c.iloc[-n-1]-1)*100) if len(c)>n and c.iloc[-n-1]>0 else None
            v=h.Volume.dropna(); prior=v.iloc[-21:-1].mean()
            row.update({"SMA20":c.tail(20).mean() if len(c)>=20 else None,"SMA50":c.tail(50).mean() if len(c)>=50 else None,"50-session change %":(c.iloc[-1]/c.iloc[-51]-1)*100 if len(c)>50 else None,"Latest volume":v.iloc[-1] if len(v) else None,"Relative volume":v.iloc[-1]/prior if len(v)>20 and prior>0 else None,"Daily volatility %":c.pct_change().tail(20).std()*100})
            rows.append(row)
        except (KeyError,IndexError,TypeError,ValueError): continue
    return rows

def crypto_batch(page):
    r=requests.get("https://api.coingecko.com/api/v3/coins/markets",params={"vs_currency":"usd","order":"market_cap_desc","per_page":250,"page":page,"price_change_percentage":"24h,7d,30d,90d"},timeout=20)
    r.raise_for_status()
    rows=[]
    for c in r.json():
        row={"Asset":c["id"],"Name":c["name"]+" ("+c["symbol"].upper()+")","Market":"Crypto","Price":c.get("current_price"),"Data date":c.get("last_updated"),"Checked":pd.Timestamp.now(tz="UTC").isoformat()}
        for days,key in [(1,"24h"),(7,"7d"),(30,"30d"),(90,"90d")]:
            row[f"{days}d %"]=c.get(f"price_change_percentage_{key}_in_currency")
        row.update({"Symbol":c["symbol"].upper(),"Coin name":c["name"],"Market cap":c.get("market_cap"),"24h volume":c.get("total_volume")})
        rows.append(row)
    return rows

def scan():
    st.subheader("Shared market coverage")
    st.caption("US exchange-listed securities and up to 2,500 crypto assets by market cap. Stocks use daily adjusted closes (1/5/21/63 trading sessions); crypto uses calendar-day returns. Not live intraday alerts.")
    enabled=st.checkbox("Enable rotating broad-market scans",value=True,key="decline_enable")
    batch=st.selectbox("Stocks per scan",[25,50,100],index=1,key="decline_batch")
    state=st.session_state.setdefault("decline_state",{"cursor":0,"page":1,"rows":{},"last":0,"status":""})
    manual=st.button("Scan next batch",key="decline_manual")
    if manual or (enabled and time.time()-state["last"]>=300):
        state["last"]=time.time()
        errors=[]
        with st.spinner("Checking next stock and crypto batches..."):
            try:
                symbols=universe()
                if not symbols: raise ValueError("Empty stock universe")
                start=state["cursor"]%len(symbols)
                selected=symbols[start:start+batch]
                rows=stock_batch(selected)
                for row in rows: state["rows"][("Stock",row["Asset"])]=row
                if rows: state["cursor"]=(start+len(selected))%len(symbols)
                if len(rows)<len(selected): errors.append(f"Stock data returned for {len(rows)} of {len(selected)} requested symbols.")
                state["universe_size"]=len(symbols)
            except Exception as exc: errors.append("Stock scan: "+str(exc))
            try:
                rows=crypto_batch(state["page"])
                for row in rows: state["rows"][("Crypto",row["Asset"])]=row
                state["page"]=state["page"]%10+1 if rows else 1
            except Exception as exc: errors.append("Crypto scan: "+str(exc))
        state["status"]="; ".join(errors) or "Batch completed."
    st.write(state["status"])
    frame=pd.DataFrame(list(state["rows"].values()))
    return frame

def render(frame):
    st.subheader("Market decline scanner")
    if frame.empty:
        st.info("Enable scanning or scan the next batch to populate results.")
        return
    state=st.session_state["decline_state"]
    a,b,c=st.columns(3)
    a.metric("Stock universe",state.get("universe_size","Unknown"))
    b.metric("Stocks with data",int((frame.Market=="Stock").sum()))
    c.metric("Crypto with data",int((frame.Market=="Crypto").sum()))
    st.caption("Coverage accumulates in this browser session; restarting or disconnecting can reset results. Older batches may be stale. No new permanent database.")
    market=st.selectbox("Asset class",["All","Stock","Crypto"],key="decline_market")
    window=st.selectbox("Decline period",[1,7,30,90],format_func=lambda n:f"{n} days",key="decline_window")
    cutoff=st.slider("Minimum decline (%)",1,90,{1:5,7:10,30:15,90:25}[window],key=f"decline_cutoff{window}")
    view=frame.copy()
    if market!="All": view=view[view.Market==market]
    col=f"{window}d %"
    view[col]=pd.to_numeric(view[col],errors="coerce")
    view=view[view[col]<=-cutoff].sort_values(col)
    st.metric("Matching declines",len(view))
    st.dataframe(view,use_container_width=True,hide_index=True)
    st.download_button("Export decline results",view.to_csv(index=False),"declines.csv","text/csv")
    if not view.empty:
        st.bar_chart(view.head(20).set_index("Name")[col])
    st.caption("Research next: verify the quote and date, check earnings or official disclosures, compare with sector/market performance, and consider liquidity, splits and missing data. A decline alone does not establish value or predict recovery.")
