# Promise v5.0 Stage 3: 池子内完整回测
# Stage 1验证池子规模 ✅, Stage 2验证门禁触发 ✅
# Stage 3: gtja191因子评分 + 以损定仓 + 模拟交易
import pandas as pd, numpy as np, os, sys, time, warnings
warnings.filterwarnings('ignore')

DATA_DIR = r'D:\PromiseDB\tushare\daily'
CAPITAL = 20000; MIN_CASH = 2000; SINGLE_CAP = 5000
YEAR = int(sys.argv[1]) if len(sys.argv) > 1 else 2023
N_SAMPLE = 500

t0 = time.time()
df = pd.read_parquet(os.path.join(DATA_DIR, f'daily_{YEAR}.parquet'))
df = df.sort_values(['ts_code','trade_date'])
dates = sorted(df['trade_date'].unique())

# ── Pool: 成交额>=5000万, 股价1-25, 非创业板/科创板/ST ──
code_ok = set()
for code, g in df.groupby('ts_code', sort=False):
    if str(code).startswith(('688','300')): continue
    if 'ST' in str(g.iloc[0].get('name','')): continue
    if ((g['amount'] >= 50000) & g['close'].between(1, 25)).any():
        code_ok.add(code)

# Sample top N by liquidity
code_avg_amt = {c: df[df['ts_code']==c]['amount'].mean() for c in code_ok}
pool = sorted(code_ok, key=lambda c: code_avg_amt[c], reverse=True)[:N_SAMPLE]
df = df[df['ts_code'].isin(pool)].copy()
print(f'{YEAR}: 池子{len(pool)}只 {len(dates)}天')

# ── Per-stock indicators (numpy) ──
print('指标...', end='', flush=True)
for code in pool:
    mask = df['ts_code'] == code
    idx = df[mask].index
    g = df.loc[idx].sort_values('trade_date')
    c = g['close'].values; v = g['vol'].values
    h = g['high'].values; l = g['low'].values; o = g['open'].values
    n = len(g)
    ma20=np.full(n,np.nan); vma20=np.full(n,np.nan); atr14=np.full(n,np.nan)
    hh60=np.full(n,np.nan); vwap=(h+l+c)/3; ret=np.zeros(n)
    for i in range(1,n): ret[i]=c[i]/c[i-1]-1 if c[i-1]>0 else 0
    for i in range(n):
        if i>=19: ma20[i]=np.mean(c[i-19:i+1]); vma20[i]=np.mean(v[i-19:i+1])
        if i>=59: hh60[i]=np.max(h[i-59:i+1])
    tr=np.zeros(n)
    for i in range(1,n): tr[i]=max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1]))
    for i in range(n):
        if i>=13: atr14[i]=np.mean(tr[i-13:i+1])
    df.loc[idx,'ma20']=ma20; df.loc[idx,'vol_ma20']=vma20
    df.loc[idx,'atr14']=atr14; df.loc[idx,'hh60']=hh60
    df.loc[idx,'vwap']=vwap; df.loc[idx,'ret']=ret
    df.loc[idx,'vol_ma5']=pd.Series(v).rolling(5,min_periods=5).mean().values
    df.loc[idx,'std5']=pd.Series(c).rolling(5,min_periods=5).std().values
print(f' {time.time()-t0:.0f}s')

# ── gtja191 factors ──
print('因子...', end='', flush=True)
def _rank(s): return s.rank(pct=True)*2-1
df['f184']=_rank(df['close']-df['vwap'])*_rank(df['vol']/df['vol_ma5'].replace(0,np.nan))
df['f120']=_rank(df['vwap']-df['close'])/_rank(df['vwap']+df['close']).replace(0,np.nan)
df['f114']=_rank(df['vol'])*_rank(df['std5'])
df['f163']=_rank((-1*df['ret'])*df['vol_ma20']*df['vwap']*(df['high']-df['close']))
df['f054']=-1*_rank((df['close']-df['open']).abs().rolling(10,min_periods=5).std()+(df['close']-df['open']))
df=df.fillna(0)
for f in ['f184','f120','f114','f163','f054']:
    mu,sigma=df[f].mean(),df[f].std()
    df[f+'_z']=(df[f]-mu)/(sigma if sigma>0 else 1)
df['score']=0.25*df['f184_z']+0.25*df['f120_z']+0.20*df['f114_z']+0.15*df['f163_z']+0.05*df['f054_z']
print(f' {time.time()-t0:.0f}s')

# ── Backtest ──
print('回测...', flush=True)
cash=CAPITAL; cum_pnl=0; trades=[]; positions=[]
consec_wins=0; consec_losses=0; stop_until=None
daily_buys=0; last_date=None
skip_gate=0; skip_score=0; skip_dist=0; skip_cost=0; executed=0

for di,d in enumerate(dates):
    if last_date!=d: daily_buys=0; last_date=d

    # Sell
    for pos in positions[:]:
        row=df[(df['trade_date']==d)&(df['ts_code']==pos['code'])]
        if len(row)==0: continue
        sp=row.iloc[0]['close']; pnl=(sp-pos['entry'])*pos['shares']
        cash+=pos['shares']*pos['entry']+pnl; cum_pnl+=pnl
        trades.append({'buy':pos['buy_date'],'sell':d,'code':pos['code'],'pnl':pnl,
                       'ret':(sp-pos['entry'])/pos['entry'],'win':pnl>0,
                       'entry':pos['entry'],'sell':sp,'shares':pos['shares']})
        positions.remove(pos)
        if pnl>0: consec_wins+=1; consec_losses=0
        else: consec_losses+=1; consec_wins=0

    total_eq=CAPITAL+cum_pnl
    if total_eq<=CAPITAL*0.82: break
    if stop_until and d<=stop_until: continue
    if stop_until and d>stop_until: stop_until=None; consec_losses=0
    if consec_losses>=4: stop_until=d; continue
    if daily_buys>=1: continue

    today=df[df['trade_date']==d]
    ok=today[(today['ma20'].notna())&(today['vol_ma20'].notna())&
             (today['close'].between(1,25))&(today['amount']>=50000)&
             ((today['close']>today['ma20'])|((today['pct_chg']>0)&(today['vol']>today['vol_ma20'])))]
    if len(ok)==0: skip_gate+=1; continue
    best=ok.nlargest(1,'score').iloc[0]
    if best['score']<=0: skip_score+=1; continue

    atr_v=best['atr14'] if pd.notna(best['atr14']) and best['atr14']>0 else best['close']*0.02
    # T+1止损: ATR×0.5 (单日波动≈ATR/3.7, 0.5倍合理) 或 固定2%, 取小
    stop_p=min(best['close']-atr_v*0.5, best['close']*0.98)
    dist=(best['close']-stop_p)/best['close']
    if dist<0.01 or dist>0.05: skip_dist+=1; continue
    lots=int(400//(dist*best['close']*100))
    if lots<1: lots=1
    cost=lots*best['close']*100
    if cost>SINGLE_CAP: lots=int(SINGLE_CAP//(best['close']*100))
    if lots<1: continue
    cost=lots*best['close']*100
    if cash-cost<MIN_CASH: skip_cost+=1; continue

    cash-=cost; executed+=1
    positions.append({'code':best['ts_code'],'shares':lots,'entry':best['close'],'buy_date':d})
    daily_buys+=1

# ── Results ──
n=len(trades)
print(f'\n执行统计: 买入{executed} 跳过(门禁{skip_gate} 评分{skip_score} 距离{skip_dist} 成本{skip_cost})')
if n>0:
    wr=sum(1 for t in trades if t['win'])/n*100; total=sum(t['pnl'] for t in trades)
    wins=[abs(t['ret']) for t in trades if t['win']]
    losses=[abs(t['ret']) for t in trades if not t['win']]
    wlr=(np.mean(wins)/np.mean(losses)) if wins and losses else 0
    cum=0;peak=0;mdd=0
    for t in trades: cum+=t['pnl'];peak=max(peak,cum);mdd=min(mdd,(cum-peak)/CAPITAL)
    print(f'\n{YEAR}: {n}笔 胜率{wr:.1f}% PnL{total:+.0f}元({total/CAPITAL*100:+.1f}%) 盈亏比{wlr:.2f} 回撤{mdd*100:.1f}%')
    print(f'{"买日":<10}{"卖日":<10}{"代码":<12}{"入场":>7}{"出场":>7}{"盈亏":>7}')
    for t in trades[:15]: print(f'{t["buy"]:<10}{t["sell"]:<10}{t["code"]:<12}{t["entry"]:>7.2f}{t["sell"]:>7.2f}{t["pnl"]:>+7.0f}')
else:
    print(f'\n{YEAR}: 0笔')
print(f'耗时{time.time()-t0:.0f}s')
