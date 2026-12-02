"""Virtual-only educational momentum experiment; no brokerage integration."""
import math,time
import pandas as pd
import streamlit as st

def step(state,frame):
    now=pd.Timestamp.now(tz='UTC'); quotes={}; candidates=[]
    for r in frame.to_dict('records'):
        try:
            price=float(r['Price']); a=float(r['7d %']); b=float(r['30d %']); date=pd.to_datetime(r['Data date'],utc=True)
            if not math.isfinite(price) or price<=0 or pd.isna(date) or now-date>pd.Timedelta(days=4) or date>now: continue
            key=(r['Market'],r['Asset']); quotes[key]=(price,date)
            if math.isfinite(a) and math.isfinite(b): candidates.append((a+b,key,a,b))
        except (ValueError,TypeError,KeyError): continue
    def trade(key,side,price,qty,reason):
        fee=price*qty*.001
        state['cash']+=(-1 if side=='BUY' else 1)*price*qty-fee
        state['log'].append({'Time':now.isoformat(),'Market':key[0],'Asset':key[1],'Action':side,'Price':price,'Quantity':qty,'Fee':fee,'Reason':reason})
    for key,h in list(state['hold'].items()):
        if key not in quotes: continue
        price,date=quotes[key]; h['mark']=price
        if date<=h['date']: continue
        signal=next((x for x in candidates if x[1]==key),None)
        if signal and signal[3]<0:
            trade(key,'SELL',price,h['qty'],'30-day trend turned negative'); del state['hold'][key]
    equity=state['cash']+sum(h['qty']*h['mark'] for h in state['hold'].values())
    for score,key,a,b in sorted(candidates,reverse=True):
        if len(state['hold'])>=10 or state['cash']<100: break
        if key in state['hold'] or a<=0 or b<=0: continue
        price,date=quotes[key]; budget=min(equity*.05,state['cash'])
        if budget<100: continue
        qty=budget/(price*1.001); trade(key,'BUY',price,qty,f'Positive 7d ({a:.1f}%) and 30d ({b:.1f}%) historical trends')
        state['hold'][key]={'qty':qty,'mark':price,'date':date,'entry':price}
    state['history'].append({'Time':now,'Equity':state['cash']+sum(h['qty']*h['mark'] for h in state['hold'].values())})
    state['last']=time.time()

def render(frame):
    st.subheader('Paper trading lab — virtual money only')
    st.caption('Unvalidated momentum experiment, not investment advice. No real orders, leverage or brokerage access. Simulated fills at observed quotes with 0.1% fees; no spread or slippage model. Stock quotes are adjusted daily prices. Missing quotes retain last marks.')
    def fresh(): return {'cash':10000.,'hold':{},'log':[],'history':[],'last':0}
    state=st.session_state.setdefault('paper9',fresh())
    auto=st.checkbox('Run virtual strategy automatically every 5 minutes',key='paper_auto')
    if st.button('Reset virtual portfolio'): state=fresh(); st.session_state['paper9']=state
    run=st.button('Run virtual strategy now')
    if (run or (auto and time.time()-state['last']>=300)) and not frame.empty: step(state,frame)
    equity=state['cash']+sum(h['qty']*h['mark'] for h in state['hold'].values())
    a,b,c=st.columns(3); a.metric('Virtual equity',f'${equity:,.2f}',f'{(equity/10000-1)*100:.2f}%'); b.metric('Virtual cash',f'${state["cash"]:,.2f}'); c.metric('Positions',len(state['hold']))
    st.caption('Starts with $10,000; up to 10 positions at 5% of equity each. Session-only history; results reset on session loss. Uses only scanned assets, not all listings at once.')
    if state['history']: st.line_chart(pd.DataFrame(state['history']).set_index('Time'))
    st.dataframe(pd.DataFrame([{'Market':k[0],'Asset':k[1],'Quantity':h['qty'],'Entry':h['entry'],'Last mark':h['mark'],'Value':h['qty']*h['mark']} for k,h in state['hold'].items()]),hide_index=True)
    log=pd.DataFrame(state['log']); st.dataframe(log,hide_index=True); st.download_button('Export simulated transactions',log.to_csv(index=False),'paper-trades.csv')
