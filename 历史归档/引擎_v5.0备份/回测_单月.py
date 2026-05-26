# Phase 2: 单月回测 v1.2 — 实盘模拟（仓位管理+日限1笔+T+1）
import pandas as pd, numpy as np, os, sys, warnings
warnings.filterwarnings('ignore')

DATA_DIR = r'D:\PromiseDB\tushare\daily'
YEAR, MONTH = sys.argv[1], sys.argv[2]
QUADRANT = sys.argv[3] if len(sys.argv) > 3 else '震强'
MIN_AMOUNT, MIN_CIRC_MV = 10_000, 500_000
RISK_BUDGET, MAX_POS, DAILY_LIMIT = 400, 3, 1
CAPITAL = 20000

def check_gates(group, idx):
    if idx < 60: return {}, False
    c, h, o, v = group['close'].values, group['high'].values, group['open'].values, group['vol'].values
    gates = {}
    ma20 = pd.Series(c).rolling(20).mean().values[idx]
    gates['g1'] = c[idx] > ma20 and not np.isnan(ma20)
    vm = pd.Series(v).rolling(20).mean().values[idx]
    gates['g2'] = v[idx] > vm and not np.isnan(vm)
    gates['g3'] = c[idx] > o[idx]
    hh60 = pd.Series(h).rolling(60).max().values[idx]
    gates['g4'] = c[idx] < hh60 * 0.95 and not np.isnan(hh60)
    pct = (c[idx]/c[idx-1]-1) if idx > 0 else 0
    gates['g5'] = pct > -0.098
    return gates, all(gates.values())

def calc_lots(entry, stop, budget=RISK_BUDGET):
    dist = entry - stop
    if dist <= 0: return 0
    pct = dist / entry
    if pct < 0.01 or pct > 0.05: return 0
    lots = int(budget // (dist * 100))
    if lots * entry * 100 > 5000: lots = int(5000 // (entry * 100))
    return max(0, lots)

print(f"Phase 2: {YEAR}年{MONTH}月 | {QUADRANT} | 实盘模拟")
prefix = f"{YEAR}{MONTH}"
df = pd.read_parquet(os.path.join(DATA_DIR, f'daily_{YEAR}.parquet'))
df = df.sort_values(['ts_code','trade_date'])
dates = sorted([d for d in df['trade_date'].unique() if str(d).startswith(prefix)])
print(f"交易日: {len(dates)}")

positions = []      # [{code, lots, entry, stop, buy_date}]
trades = []         # 已完结交易
cum_pnl = 0; cash = CAPITAL
consec_losses = 0; cons_wins = 0

for di, d in enumerate(dates):
    # === 1. 处理持仓：T+1日尾盘卖出 ===
    for pos in positions[:]:
        pos_data = df[(df['ts_code'] == pos['code']) & (df['trade_date'] == d)]
        if len(pos_data) > 0:
            sell_price = pos_data.iloc[0]['close']
            pnl = (sell_price - pos['entry']) * pos['lots'] * 100
            cash += pos['lots'] * pos['entry'] * 100 + pnl
            cum_pnl += pnl
            trades.append({'buy_date': pos['buy_date'], 'sell_date': d, 'code': pos['code'],
                          'entry': pos['entry'], 'sell': sell_price, 'lots': pos['lots'],
                          'pnl': pnl, 'ret': (sell_price-pos['entry'])/pos['entry'], 'win': pnl > 0})
            if pnl > 0: cons_wins += 1; consec_losses = 0
            else: consec_losses += 1; cons_wins = 0
            positions.remove(pos)

    # === 2. 风控检查 ===
    if consec_losses >= 4:      # 停仓
        daily_pnl = sum(t['pnl'] for t in trades if t['sell_date'] == d)
        print(f"  {d}: STOP(连亏{consec_losses}) | 持仓{len(positions)}")
        continue
    if len(positions) >= MAX_POS:
        print(f"  {d}: FULL({len(positions)}/{MAX_POS}) | PnL={sum(t['pnl'] for t in trades if t['sell_date']==d):+.0f}")
        continue
    if cum_pnl <= CAPITAL * (-0.18):  # 熔断
        print(f"  {d}: CIRCUIT BREAKER")
        break

    # === 3. 扫描新信号（日限1笔）===
    today = df[df['trade_date'] == d]
    pool = today[today['amount'] >= MIN_AMOUNT].copy()
    if 'circ_mv' in pool.columns:
        pool = pool[pool['circ_mv'] >= MIN_CIRC_MV]

    best_signal = None
    for code in pool['ts_code'].unique():
        group = df[df['ts_code'] == code].sort_values('trade_date').reset_index(drop=True)
        mask = group['trade_date'] == d
        if not mask.any(): continue
        idx = group.index[mask][0]
        if idx < 61: continue

        gates, passed = check_gates(group, idx)
        if not passed: continue

        row = group.iloc[idx]
        if idx + 1 >= len(group): continue

        entry = row['close']   # 以收盘价估算T+1入场
        stop_p = row['low'] * 0.99
        lots = calc_lots(entry, stop_p)
        if lots == 0: continue

        # 按预期风险收益比排序，取最优
        exp_ret = (row['close'] - stop_p) / row['close']
        if best_signal is None or exp_ret > best_signal[0]:
            best_signal = (exp_ret, code, lots, entry, stop_p, gates)

    # === 4. 执行买入 ===
    day_pnl = sum(t['pnl'] for t in trades if t['sell_date'] == d)
    if best_signal:
        _, code, lots, entry, stop_p, gates = best_signal
        cost = lots * entry * 100
        if cost <= cash - 2000:  # 保留最低现金
            positions.append({'code': code, 'lots': lots, 'entry': entry, 'stop': stop_p, 'buy_date': d})
            cash -= cost
            print(f"  {d}: BUY {code} {lots}手@{entry:.2f} | 持仓{len(positions)}/{MAX_POS} | 现金{cash:.0f}")
        else:
            print(f"  {d}: SKIP(现金不足 {cash:.0f}<{cost+2000:.0f}) | 持仓{len(positions)}")
    else:
        print(f"  {d}: NOSIG | 持仓{len(positions)}/{MAX_POS} | 现金{cash:.0f}")

# 月末清仓
for pos in positions[:]:
    last_day = dates[-1]
    pos_data = df[(df['ts_code'] == pos['code']) & (df['trade_date'] == last_day)]
    if len(pos_data) > 0:
        sell_price = pos_data.iloc[0]['close']
        pnl = (sell_price - pos['entry']) * pos['lots'] * 100
        cum_pnl += pnl
        trades.append({'buy_date': pos['buy_date'], 'sell_date': last_day, 'code': pos['code'],
                      'entry': pos['entry'], 'sell': sell_price, 'lots': pos['lots'],
                      'pnl': pnl, 'ret': (sell_price-pos['entry'])/pos['entry'], 'win': pnl > 0})

print(f'\n{"="*50}')
print(f'{YEAR}年{MONTH}月: {len(trades)}笔完结交易')
if trades:
    wr = sum(1 for t in trades if t['win']) / len(trades) * 100
    total = sum(t['pnl'] for t in trades)
    aw = np.mean([t['ret'] for t in trades if t['win']]) * 100 if any(t['win'] for t in trades) else 0
    al = np.mean([t['ret'] for t in trades if not t['win']]) * 100 if any(not t['win'] for t in trades) else 0
    wl = abs(aw/al) if al != 0 else 0
    print(f'  胜率: {wr:.1f}% | 总收益: {total:+.0f}元 | 盈亏比: {wl:.2f}')
    print(f'  平均盈: {aw:+.2f}% | 平均亏: {al:+.2f}%')
    print(f'  连续盈利: max={max([0]+[sum(1 for _ in g) for k,g in __import__("itertools").groupby([t["win"] for t in trades]) if k])} 连续亏损: max={max([0]+[sum(1 for _ in g) for k,g in __import__("itertools").groupby([t["win"] for t in trades]) if not k])}')
