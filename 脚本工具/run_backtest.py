# Promise v5.0 全量回测引擎
# 基于盈丰模块引擎 + 韵衡风控底线 + gtja191因子
# 2026-05-26 | 从 脚本工具/ 目录运行: cd 脚本工具 && python run_backtest.py 2025

import sys, os, time, json
import pandas as pd, numpy as np

# 确保运行时 cwd 正确
_script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(_script_dir)
sys.path.insert(0, _script_dir)

from engine.signal_generator import SignalGenerator

# ── 回测参数 ──
CAPITAL = 20000
MIN_CASH = 2000
SINGLE_CAP = 5000
DATA_DIR = r'D:\PromiseDB\tushare\daily'
# 热手/冷手 (R3终裁)
HOT1_WINS, HOT2_WINS = 3, 5
COLD1_LOSSES, COLD2_LOSSES = 2, 3
STOP_LOSSES = 4
STOP_DAYS = 5
# 阶梯缩减
LADDER = [(0.00, 1.0), (0.03, 0.75), (0.07, 0.50), (0.10, 0.0)]

def load_date_list(year):
    """获取年份的所有交易日"""
    f = os.path.join(DATA_DIR, f'daily_{year}.parquet')
    if not os.path.exists(f):
        return []
    df = pd.read_parquet(f)
    return sorted(df['trade_date'].unique())

def get_risk_budget(consec_wins, consec_losses, cum_pnl, prev_mult):
    """热手/冷手 + 阶梯缩减"""
    base = 400
    # 热手/冷手
    hand_mult = 1.0
    if consec_wins >= HOT2_WINS: hand_mult = 1.50
    elif consec_wins >= HOT1_WINS: hand_mult = 1.25
    elif consec_losses >= COLD2_LOSSES: hand_mult = 0.50
    elif consec_losses >= COLD1_LOSSES: hand_mult = 0.75
    # 阶梯
    loss_pct = abs(cum_pnl) / CAPITAL if cum_pnl < 0 else 0
    ladder_mult = 1.0
    for t, m in sorted(LADDER, reverse=True):
        if loss_pct >= t: ladder_mult = m; break
    # 逐级恢复
    if prev_mult < 1.0 and ladder_mult > prev_mult:
        steps = [m for _, m in LADDER]
        idx = steps.index(prev_mult)
        if ladder_mult not in steps or steps.index(ladder_mult) > idx + 1:
            ladder_mult = steps[idx + 1]
    budget = int(base * min(hand_mult, ladder_mult))
    return max(0, budget), hand_mult, ladder_mult

def backtest_year(year, gen, quadrant='震荡偏强'):
    """单年回测"""
    dates = load_date_list(year)
    if not dates:
        print(f"  {year}: 无数据")
        return None

    cash = CAPITAL
    cum_pnl = 0
    consec_wins = 0
    consec_losses = 0
    stop_until = None
    prev_ladder_mult = 1.0
    positions = []
    trades = []
    daily_buys = 0

    print(f"  {year}: {len(dates)}交易日", end='', flush=True)

    for di, d in enumerate(dates):
        daily_buys = 0  # 每日重置
        total_equity = cash + sum(p.get('cost', 0) for p in positions) + cum_pnl

        # 卖出T+1持仓
        for pos in positions[:]:
            sell_price = _get_close(pos['code'], d, gen.loader)
            if sell_price is None: continue
            pnl = (sell_price - pos['entry']) * pos['shares']
            cash += pos['shares'] * pos['entry'] + pnl
            cum_pnl += pnl
            win = pnl > 0
            if win: consec_wins += 1; consec_losses = 0
            else: consec_losses += 1; consec_wins = 0
            trades.append({'buy_date': pos['buy_date'], 'sell_date': d,
                          'code': pos['code'], 'shares': pos['shares'],
                          'entry': pos['entry'], 'sell': sell_price,
                          'pnl': pnl, 'ret': (sell_price-pos['entry'])/pos['entry'], 'win': win})
            positions.remove(pos)

        total_equity = CAPITAL + cum_pnl

        # 熔断
        if total_equity <= CAPITAL * 0.82:
            print(f" BREAKER@{d}", end='')
            break

        # 停仓
        if stop_until and d <= stop_until:
            continue
        if stop_until and d > stop_until:
            stop_until = None; consec_losses = 0
        if consec_losses >= STOP_LOSSES:
            stop_until = d; continue

        # 日买限制
        if daily_buys >= 1:
            continue

        # 热手/冷手状态
        budget, _, ladder_mult = get_risk_budget(consec_wins, consec_losses, cum_pnl, prev_ladder_mult)
        prev_ladder_mult = ladder_mult
        if budget == 0:
            continue

        hc_state = 'standard'
        if consec_wins >= HOT2_WINS: hc_state = 'hot_2'
        elif consec_wins >= HOT1_WINS: hc_state = 'hot_1'
        elif consec_losses >= COLD2_LOSSES: hc_state = 'cold_2'
        elif consec_losses >= COLD1_LOSSES: hc_state = 'cold_1'

        # 生成信号
        try:
            result = gen.generate(int(d), quadrant=quadrant, hot_cold_state=hc_state)
        except:
            continue

        for signal in result.get('signals', []):
            if len(positions) >= 3: break
            if cash - signal['cost'] < MIN_CASH: continue
            if signal['shares'] == 0: continue

            # 韵衡风控: 一次性过6关
            try:
                sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '短择引擎'))
                from risk_control import RiskController
                rc = RiskController()
                rc.buy_count_today = daily_buys
                passed, results = rc.pre_trade_check(signal, positions, cash, total_equity)
                if not passed: continue
            except: pass

            positions.append({'code': signal['code'], 'shares': signal['shares'],
                            'entry': signal['price'], 'buy_date': d, 'cost': signal['cost']})
            cash -= signal['cost']
            daily_buys += 1
            if len(positions) >= 3: break

        if (di+1) % 50 == 0:
            print('.', end='', flush=True)

    # 年末清仓
    for pos in positions[:]:
        sell_price = _get_close(pos['code'], dates[-1], gen.loader)
        if sell_price is None: continue
        pnl = (sell_price - pos['entry']) * pos['shares']
        cum_pnl += pnl
        trades.append({'buy_date': pos['buy_date'], 'sell_date': dates[-1],
                      'code': pos['code'], 'shares': pos['shares'],
                      'entry': pos['entry'], 'sell': sell_price,
                      'pnl': pnl, 'ret': (sell_price-pos['entry'])/pos['entry'], 'win': pnl > 0})

    # 统计
    n = len(trades)
    if n == 0:
        print(f" 0笔")
        return {'year': year, 'trades': 0, 'pnl': 0, 'return': 0, 'wr': 0, 'wlr': 0, 'mdd': 0}

    wr = sum(1 for t in trades if t['win']) / n * 100
    total = sum(t['pnl'] for t in trades)
    wins = [t['ret'] for t in trades if t['win']]
    losses = [t['ret'] for t in trades if not t['win']]
    avg_win = np.mean(wins)*100 if wins else 0
    avg_loss = abs(np.mean(losses)*100) if losses else 1
    wlr = avg_win/avg_loss if avg_loss else 0
    cum = 0; peak = 0; mdd = 0
    for t in trades: cum += t['pnl']; peak = max(peak, cum); mdd = min(mdd, (cum-peak)/CAPITAL)

    print(f" {n}笔 胜率{wr:.0f}% PnL{total:+.0f} 回撤{mdd*100:.1f}%")
    return {'year': year, 'trades': n, 'pnl': round(total), 'return': round(total/CAPITAL*100,1),
            'wr': round(wr,1), 'wlr': round(wlr,1), 'mdd': round(mdd*100,1), 'avg_win': round(avg_win,1), 'avg_loss': round(avg_loss,1)}

def _get_close(code, date_str, loader):
    """从DataLoader缓存读收盘价"""
    try:
        year = int(str(date_str)[:4])
        df = loader.load_year(year)
        if df is None: return None
        d = int(date_str)
        row = df[(df['trade_date'] == d) & (df['ts_code'] == code)]
        if len(row) == 0: return None
        return float(row.iloc[0]['close'])
    except:
        return None

if __name__ == '__main__':
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2025
    quad = sys.argv[2] if len(sys.argv) > 2 else '震荡偏强'

    print(f"Promise v5.0 全量回测 | {year}年 | 象限={quad}")
    t0 = time.time()

    gen = SignalGenerator('config.json')
    result = backtest_year(year, gen, quad)

    if result:
        print(f"\n{'='*50}")
        print(f"{year}年: {result['trades']}笔 | 胜率{result['wr']}% | PnL{result['pnl']:+.0f}元({result['return']:+.1f}%)")
        if result['wlr'] > 0:
            print(f"  盈亏比{result['wlr']:.1f} | 回撤{result['mdd']}%")
        print(f"  耗时{time.time()-t0:.0f}s")
