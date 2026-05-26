# Promise v5.0 终版回测 — 池子+gtja191因子+3%止损+T+1
# 逐年跑 2019-2025
import pandas as pd, numpy as np, os, sys, time, warnings
warnings.filterwarnings('ignore')
DATA_DIR=r'D:\PromiseDB\tushare\daily'
CAPITAL=20000;RISK=400;STOP_PCT=0.03;N_SAMPLE=500

def backtest_year(year):
    t0=time.time()
    df=pd.read_parquet(os.path.join(DATA_DIR,f'daily_{year}.parquet'))
    df=df.sort_values(['ts_code','trade_date']);dates=sorted(df['trade_date'].unique())
    ok=set()
    for c,g in df.groupby('ts_code',sort=False):
        if str(c).startswith(('688','300')) or 'ST' in str(g.iloc[0].get('name','')): continue
        if ((g['amount']>=50000)&g['close'].between(1,25)).any(): ok.add(c)
    pool=sorted(ok,key=lambda c:df[df['ts_code']==c]['amount'].mean(),reverse=True)[:N_SAMPLE]
    df=df[df['ts_code'].isin(pool)]

    df['ma20']=df.groupby('ts_code')['close'].rolling(20,min_periods=20).mean().reset_index(0,drop=True)
    df['vma20']=df.groupby('ts_code')['vol'].rolling(20,min_periods=20).mean().reset_index(0,drop=True)
    df['vwap']=(df['high']+df['low']+df['close'])/3
    df['ret']=df.groupby('ts_code')['close'].pct_change()
    df['vol_ma5']=df.groupby('ts_code')['vol'].rolling(5,min_periods=5).mean().reset_index(0,drop=True)
    df['std5']=df.groupby('ts_code')['close'].rolling(5,min_periods=5).std().reset_index(0,drop=True)
    def _rk(s):return s.rank(pct=True)*2-1
    df['f184']=_rk(df['close']-df['vwap'])*_rk(df['vol']/df['vol_ma5'].replace(0,np.nan))
    df['f120']=_rk(df['vwap']-df['close'])/_rk(df['vwap']+df['close']).replace(0,np.nan)
    df['f114']=_rk(df['vol'])*_rk(df['std5'])
    df['f163']=_rk((-1*df['ret'])*df['vma20']*df['vwap']*(df['high']-df['close']))
    df['f054']=-1*_rk((df['close']-df['open']).abs().rolling(10,min_periods=5).std()+(df['close']-df['open']))
    df=df.fillna(0)
    for f in ['f184','f120','f114','f163','f054']:
        mu,sigma=df[f].mean(),df[f].std();df[f+'_z']=(df[f]-mu)/(sigma if sigma>0 else 1)
    df['score']=0.25*df['f184_z']+0.25*df['f120_z']+0.20*df['f114_z']+0.15*df['f163_z']+0.05*df['f054_z']

    trades=[];cash=CAPITAL;cum_pnl=0;positions=[];daily_buys=0;last_d=None
    cw=0;cl=0;su=None

    for i in range(60,len(dates)):
        d=dates[i];nd=dates[i+1] if i+1<len(dates) else None
        if nd is None:break
        if last_d!=d:daily_buys=0;last_d=d

        for pos in positions[:]:
            try:nd_r=df[(df['trade_date']==nd)&(df['ts_code']==pos['code'])].iloc[0]
            except:continue
            tl=df[(df['trade_date']==d)&(df['ts_code']==pos['code'])]
            sp=0;reason=''
            if len(tl)>0 and tl.iloc[0]['low']<=pos['stop']:sp=pos['stop'];reason='止损'
            elif nd_r['open']<=pos['stop']:sp=nd_r['open'];reason='跳空'
            else:sp=nd_r['close'];reason='T+1'
            pnl=(sp-pos['entry'])*pos['shares']
            cash+=pos['shares']*pos['entry']+pnl;cum_pnl+=pnl
            trades.append({'buy':pos['buy_date'],'code':pos['code'],'pnl':pnl,
                           'ret':(sp-pos['entry'])/pos['entry'],'win':pnl>0,'reason':reason})
            positions.remove(pos)
            if pnl>0:cw+=1;cl=0
            else:cl+=1;cw=0

        if CAPITAL+cum_pnl<=CAPITAL*0.82:break
        if su and d<=su:continue
        if su and d>su:su=None;cl=0
        if cl>=4:su=d;continue
        if daily_buys>=1:continue
        if cash<2000:continue

        today=df[df['trade_date']==d]
        ok2=today[(today['ma20'].notna())&(today['vma20'].notna())&
                  (today['close'].between(1,25))&(today['amount']>=50000)&
                  ((today['close']>today['ma20'])|((today['pct_chg']>0)&(today['vol']>today['vma20'])))]
        if len(ok2)==0:continue
        best=ok2.nlargest(1,'score').iloc[0]

        st=best['close']*(1-STOP_PCT);lots=int(RISK//(STOP_PCT*best['close']*100))
        if lots<1:lots=1
        cost=lots*best['close']*100
        if cost>5000:lots=int(5000//(best['close']*100))
        if lots<1:continue
        cost=lots*best['close']*100
        if cash-cost<2000:continue

        cash-=cost;daily_buys+=1
        positions.append({'code':best['ts_code'],'shares':lots,'entry':best['close'],'stop':st,'buy_date':d})

    n=len(trades)
    if n>0:
        wr=sum(1 for t in trades if t['win'])/n*100;rets=[t['ret'] for t in trades]
        tr=np.prod([1+r for r in rets])-1
        sr=np.mean(rets)/np.std(rets)*np.sqrt(252) if np.std(rets)>0 else 0
        cum=0;pk=0;mdd=0
        for r in rets:cum+=r;pk=max(pk,cum);mdd=min(mdd,cum-pk)
        stops=sum(1 for t in trades if t['reason']=='止损')
        gaps=sum(1 for t in trades if t['reason']=='跳空')
        avg_ret=np.mean(rets)*100;med_ret=np.median(rets)*100
        best_wr=0;worst_wr=100
        return {'year':year,'n':n,'wr':round(wr,1),'tr':round(tr*100,1),'sr':round(sr,2),
                'mdd':round(mdd*100,1),'stops':stops,'gaps':gaps,
                'avg_ret':round(avg_ret,1),'med_ret':round(med_ret,1),'time':round(time.time()-t0)}
    return {'year':year,'n':0,'tr':0,'wr':0,'time':round(time.time()-t0)}

if __name__=='__main__':
    years=[int(sys.argv[1])] if len(sys.argv)>1 else list(range(2019,2026))
    results=[]
    for y in years:
        r=backtest_year(y);results.append(r)
        if r['n']>0:
            print(f"{r['year']}: {r['n']}笔 胜率{r['wr']}% 累计{r['tr']:+.1f}% 夏普{r['sr']} 回撤{r['mdd']}% 止损{r['stops']}次 | {r['time']}s")
        else:
            print(f"{r['year']}: 0笔 | {r['time']}s")

    valid=[r for r in results if r['n']>0]
    if valid:
        total_n=sum(r['n'] for r in valid)
        total_tr=sum(r['tr'] for r in valid)
        avg_wr=np.mean([r['wr'] for r in valid])
        print(f'\n汇总 {len(years)}年: {total_n}笔 均胜率{avg_wr:.1f}% 总收益{total_tr:+.1f}%')
