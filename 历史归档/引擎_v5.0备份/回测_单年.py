# Phase 3: 单年回测 v1.1 — 动态池子
"""
池子规则（回测铁律#2）：
- 每日池子 = 当日所有已上市股票
- 排除：上市不足60交易日 / 当日停牌(无数据) / 成交额<1000万
- 按成交额降序取前500只保证流动性
- 每只股票只用当日及之前数据——不用未来数据
"""
import pandas as pd, numpy as np, os, sys, warnings
warnings.filterwarnings('ignore')

DATA_DIR = r'D:\PromiseDB\tushare\daily'
YEAR = sys.argv[1] if len(sys.argv) > 1 else '2025'
QUADRANT = sys.argv[2] if len(sys.argv) > 2 else '震强'
MIN_AMOUNT = 10_000    # 日成交额>1000万元（千元单位）
MIN_CIRC_MV = 500_000   # 流通市值>5亿（千元单位）

def check_gates(group, idx):
    if idx < 60: return {}, False
    c, h, o, v = group['close'].values, group['high'].values, group['open'].values, group['vol'].values
    gates = {}
    ma20 = pd.Series(c).rolling(20).mean().values[idx]
    gates['g1_ma20'] = c[idx] > ma20 and not np.isnan(ma20)
    vm = pd.Series(v).rolling(20).mean().values[idx]
    gates['g2_vol'] = v[idx] > vm and not np.isnan(vm)
    gates['g3_close_up'] = c[idx] > o[idx]
    hh60 = pd.Series(h).rolling(60).max().values[idx]
    gates['g4_not_high'] = c[idx] < hh60 * 0.95 and not np.isnan(hh60)
    pct = (c[idx]/c[idx-1]-1) if idx > 0 else 0
    gates['g5_not_limit'] = pct > -0.098
    return gates, all(gates.values())

def calc_lots(entry, stop, budget=400):
    dist = entry - stop
    if dist <= 0: return 0
    pct = dist / entry
    if pct < 0.01 or pct > 0.05: return 0
    lots = int(budget // (dist * 100))
    if lots * entry * 100 > 5000: lots = int(5000 // (entry * 100))
    return max(0, lots)

print(f"Phase 3: {YEAR}年单年回测 | {QUADRANT} | 动态池子(成交>1000万+市值>5亿)")
df = pd.read_parquet(os.path.join(DATA_DIR, f'daily_{YEAR}.parquet'))
df = df.sort_values(['ts_code', 'trade_date'])
dates = sorted(df['trade_date'].unique())
print(f"交易日: {len(dates)} | 总股票: {df['ts_code'].nunique()}")

trades = []
pool_sizes = []

for di, d in enumerate(dates):
    today = df[df['trade_date'] == d]

    # === 构建当日候选池（动态，不固定数量）===
    # 1. 流动性门槛：成交额>1000万
    pool = today[today['amount'] >= MIN_AMOUNT].copy()
    # 2. 质量门槛：流通市值>5亿（排除壳股/仙股）
    if 'circ_mv' in pool.columns:
        pool = pool[pool['circ_mv'] >= MIN_CIRC_MV]
    # 3. 不人为截断数量——让市场流动性决定池子大小
    pool_codes = set(pool['ts_code'].unique())
    pool_sizes.append(len(pool_codes))

    if di % 50 == 0:
        print(f"  进度: {di}/{len(dates)} ({d}) 池={len(pool_codes)}只")

    for code in pool_codes:
        group = df[df['ts_code'] == code].sort_values('trade_date').reset_index(drop=True)
        mask = group['trade_date'] == d
        if not mask.any(): continue
        idx = group.index[mask][0]
        if idx < 61: continue  # 上市不足60交易日

        gates, passed = check_gates(group, idx)
        if not passed: continue

        row = group.iloc[idx]
        if idx + 1 >= len(group): continue
        next_row = group.iloc[idx+1]

        entry = next_row['open']
        stop_price = row['low'] * 0.99
        lots = calc_lots(entry, stop_price)
        if lots == 0: continue

        sell = next_row['close']
        ret = (sell - entry) / entry
        pnl = ret * lots * entry * 100

        trades.append({
            'date': d, 'code': code, 'lots': lots,
            'entry': entry, 'sell': sell,
            'ret': ret, 'pnl': pnl, 'win': ret > 0
        })

print(f'\n{"="*50}')
print(f'{YEAR}年回测结果:')
print(f'  日均池子: {np.mean(pool_sizes):.0f}只')
print(f'  交易笔数: {len(trades)}')
if trades:
    wr = sum(1 for t in trades if t['win']) / len(trades) * 100
    total_pnl = sum(t['pnl'] for t in trades)
    avg_win = np.mean([t['ret'] for t in trades if t['win']]) * 100 if any(t['win'] for t in trades) else 0
    avg_loss = np.mean([t['ret'] for t in trades if not t['win']]) * 100 if any(not t['win'] for t in trades) else 0
    max_dd_pct = 0; cum = 0; peak = 0
    for t in trades:
        cum += t['pnl']
        peak = max(peak, cum)
        max_dd_pct = min(max_dd_pct, (cum - peak) / 20000)
    wl = abs(avg_win/avg_loss) if avg_loss != 0 else 0

    print(f'  胜率: {wr:.1f}%')
    print(f'  总收益: {total_pnl:+.0f}元 ({total_pnl/20000*100:+.1f}%)')
    print(f'  最大回撤: {max_dd_pct*100:.1f}%')
    print(f'  平均盈利: {avg_win:+.2f}% | 平均亏损: {avg_loss:+.2f}%')
    print(f'  盈亏比: {wl:.2f}')
    print(f'  日均交易: {len(trades)/len(dates):.2f}笔')
    print(f'  期望值: {wr/100*avg_win + (1-wr/100)*avg_loss:+.2f}%/笔')
print(f'{"="*50}')
