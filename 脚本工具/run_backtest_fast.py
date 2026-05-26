# Promise v5.0 向量化回测 — 全年因子一次算，每日信号秒级筛选
# 2026-05-26 | 适配内存受限ThinkPad (8GB)
import pandas as pd, numpy as np, os, sys, time, warnings
warnings.filterwarnings('ignore')

DATA_DIR = r'D:\PromiseDB\tushare\daily'
CAPITAL = 20000

def _rank(s): return s.rank(pct=True) * 2 - 1

def backtest_vectorized(year, n_top_stocks=200):
    """向量化回测: 预计算全年因子 → 每日排名选股"""
    t0 = time.time()

    # 加载+过滤
    df = pd.read_parquet(os.path.join(DATA_DIR, f'daily_{year}.parquet'))
    df = df.sort_values(['ts_code','trade_date'])
    avg_amt = df.groupby('ts_code')['amount'].mean()
    valid = avg_amt[avg_amt >= 50000].index  # >5000万日均成交
    df = df[df['ts_code'].isin(valid)]
    # 取日均成交最大的N只
    top_codes = avg_amt[valid].nlargest(n_top_stocks).index
    df = df[df['ts_code'].isin(top_codes)]

    codes = sorted(df['ts_code'].unique())
    dates = sorted(df['trade_date'].unique())
    print(f"  {year}年: {len(codes)}只×{len(dates)}天", end='', flush=True)

    # 向量化计算因子 — 循环每只股票确保时序正确
    result_parts = []
    for code, g in df.groupby('ts_code', sort=False):
        g = g.sort_values('trade_date')
        g['ma20'] = g['close'].rolling(20, min_periods=20).mean()
        g['vol_ma5'] = g['vol'].rolling(5, min_periods=5).mean()
        g['vol_ma20'] = g['vol'].rolling(20, min_periods=20).mean()
        g['std5'] = g['close'].rolling(5, min_periods=5).std()
        g['hh60'] = g['high'].rolling(60, min_periods=60).max()
        g['ret'] = g['close'].pct_change()
        tr = np.maximum(g['high']-g['low'],
                np.maximum(abs(g['high']-g['close'].shift(1)),
                           abs(g['low']-g['close'].shift(1))))
        g['atr14'] = pd.Series(tr).ewm(span=14, adjust=False, min_periods=14).mean().values
        g['vwap'] = (g['high'] + g['low'] + g['close']) / 3
        g['intra_range'] = (g['close'] - g['open']).abs()
        result_parts.append(g)
    df = pd.concat(result_parts, ignore_index=True)

    # gtja191 Top 5 因子
    df['f184'] = _rank(df['close'] - df['vwap']) * _rank(df['vol'] / df['vol_ma5'].replace(0, np.nan))
    df['f120'] = _rank(df['vwap'] - df['close']) / _rank(df['vwap'] + df['close']).replace(0, np.nan)
    # f114 corr per stock
    corr_parts = []
    for code, g in df.groupby('ts_code', sort=False):
        g = g.sort_values('trade_date')
        g['vol_corr'] = g['close'].rolling(5).corr(g['vol'])
        corr_parts.append(g)
    df = pd.concat(corr_parts, ignore_index=True)
    df['f114'] = _rank(df['vol']) * _rank(df['std5']) * _rank(df['vol_corr'].fillna(0))
    df['f163'] = _rank((-1*df['ret'])*df['vol_ma20']*df['vwap']*(df['high']-df['close']))
    df['f054'] = -1 * _rank(df['intra_range'].rolling(10).std() + (df['close']-df['open']) + df['close'].rolling(10).corr(df['open']))
    df = df.fillna(0)

    # Z-score + 总分
    for f in ['f184','f120','f114','f163','f054']:
        mu, sigma = df[f].mean(), df[f].std()
        df[f+'_z'] = (df[f] - mu) / (sigma if sigma > 0 else 1)
    df['score'] = 0.25*df['f184_z'] + 0.25*df['f120_z'] + 0.20*df['f114_z'] + 0.15*df['f163_z'] + 0.05*df['f054_z']

    print('.', end='', flush=True)

    # 每日筛选+模拟交易
    cash = CAPITAL; cum_pnl = 0; trades = []
    consec_wins = 0; consec_losses = 0; stop_until = None
    daily_buys = 0; positions = []; last_date = None

    for di, d in enumerate(dates):
        # 新的一天
        if last_date != d:
            daily_buys = 0
        total_equity = CAPITAL + cum_pnl

        # 卖出
        for pos in positions[:]:
            sell = df[(df['trade_date']==d) & (df['ts_code']==pos['code'])]
            if len(sell) == 0: continue
            sp = sell.iloc[0]['close']; pnl = (sp - pos['entry']) * pos['shares']
            cash += pos['shares'] * pos['entry'] + pnl; cum_pnl += pnl
            win = pnl > 0
            if win: consec_wins += 1; consec_losses = 0
            else: consec_losses += 1; consec_wins = 0
            trades.append({'buy': pos['buy_date'], 'sell': d, 'code': pos['code'],
                          'pnl': pnl, 'ret': (sp-pos['entry'])/pos['entry'], 'win': win})
            positions.remove(pos)

        # 熔断/停仓/日限
        if CAPITAL + cum_pnl <= CAPITAL * 0.82: break
        if stop_until and d <= stop_until: continue
        if stop_until and d > stop_until: stop_until = None; consec_losses = 0
        if consec_losses >= 4: stop_until = d; continue
        if daily_buys >= 1: continue

        # 当日候选
        today = df[df['trade_date'] == d]
        # 门禁对齐引擎 v2.0: Tier1(价格+成交额) + Tier2(OR: close>ma20 OR 放量上涨)
        ok = today[
            (today['close'] >= 1) & (today['close'] <= 25) &
            (today['amount'] >= 50000) &
            ((today['close'] > today['ma20']) |
             ((today['pct_chg'] > 0) & (today['vol'] > today['vol_ma20'])))
        ]
        if len(ok) == 0: continue
        best = ok.nlargest(1, 'score').iloc[0]
        if best['score'] <= 0: continue

        # 以损定仓
        atr = best['atr14'] if pd.notna(best['atr14']) and best['atr14'] > 0 else best['close'] * 0.02
        stop_price = best['close'] - atr * 1.0
        dist_pct = (best['close'] - stop_price) / best['close']
        if dist_pct < 0.01 or dist_pct > 0.05: continue
        lots = int(400 // (dist_pct * best['close'] * 100))
        if lots < 1: lots = 1
        cost = lots * best['close'] * 100
        if cost > 5000: lots = int(5000 // (best['close'] * 100))
        if lots < 1: continue
        cost = lots * best['close'] * 100
        if cash - cost < 2000: continue

        cash -= cost
        positions.append({'code': best['ts_code'], 'shares': lots, 'entry': best['close'], 'buy_date': d})
        daily_buys += 1
        last_date = d

    # 统计
    n = len(trades)
    if n == 0:
        print(f" 0笔")
        return {'year': year, 'trades': 0, 'pnl': 0, 'return': 0, 'wr': 0, 'wlr': 0, 'mdd': 0}

    wr = sum(1 for t in trades if t['win'])/n*100; total = sum(t['pnl'] for t in trades)
    wins = [abs(t['ret']) for t in trades if t['win']]
    losses = [abs(t['ret']) for t in trades if not t['win']]
    avg_win = np.mean(wins)*100 if wins else 0; avg_loss = np.mean(losses)*100 if losses else 1
    wlr = avg_win/avg_loss if avg_loss else 0
    cum = 0; peak = 0; mdd = 0
    for t in trades: cum += t['pnl']; peak = max(peak, cum); mdd = min(mdd, (cum-peak)/CAPITAL)

    elapsed = time.time() - t0
    print(f" {n}笔 胜率{wr:.0f}% PnL{total:+.0f} 回撤{mdd*100:.1f}% | {elapsed:.0f}s")
    return {'year': year, 'trades': n, 'pnl': round(total), 'return': round(total/CAPITAL*100,1),
            'wr': round(wr,1), 'wlr': round(wlr,1), 'mdd': round(mdd*100,1),
            'avg_win': round(avg_win,1), 'avg_loss': round(avg_loss,1)}

if __name__ == '__main__':
    years = [int(sys.argv[1])] if len(sys.argv) > 1 else list(range(2019, 2026))
    stocks_n = int(sys.argv[2]) if len(sys.argv) > 2 else 500

    print(f"Promise v5.0 向量化回测 | {len(years)}年 | {stocks_n}只/年")
    all_results = []
    for y in years:
        r = backtest_vectorized(y, n_top_stocks=stocks_n)
        if r: all_results.append(r)

    if all_results:
        total_trades = sum(r['trades'] for r in all_results)
        total_pnl = sum(r['pnl'] for r in all_results)
        avg_wr = np.mean([r['wr'] for r in all_results if r['trades'] > 0])
        avg_mdd = np.mean([r['mdd'] for r in all_results])
        print(f"\n{'='*60}")
        print(f"汇总 {len(years)}年: {total_trades}笔 PnL{total_pnl:+.0f}元 "
              f"胜率{avg_wr:.0f}% 回撤{avg_mdd:.1f}%")
