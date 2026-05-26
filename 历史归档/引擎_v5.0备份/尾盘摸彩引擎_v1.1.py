# Promise 尾盘摸彩引擎 v1.1
# 只做三件事：扫信号 → 执行 → 次日卖出
# 硬约束：T+1 | 20,000本金 | 不碰杠杆/ST
import pandas as pd, numpy as np, os, sys, warnings
warnings.filterwarnings('ignore')

DATA_DIR = r'D:\PromiseDB\tushare\daily'
MIN_AMOUNT = 10_000     # 日成交额>1000万元（千元）
MIN_CIRC_MV = 500_000   # 流通市值>5亿（千元）
RISK_BUDGET = 400       # 20,000 × 2%
SINGLE_CAP = 5000       # 单只上限25%
CAPITAL = 20000
MIN_CASH = 2000          # 保留最低现金

def check_gates(group, idx):
    """五道门禁——全部来自R2-R4调研验证"""
    if idx < 60: return {}, False
    c, h, o, v = group['close'].values, group['high'].values, group['open'].values, group['vol'].values
    gates = {}
    ma20 = pd.Series(c).rolling(20).mean().values[idx]
    gates['ma20'] = c[idx] > ma20 and not np.isnan(ma20)
    vm = pd.Series(v).rolling(20).mean().values[idx]
    gates['vol'] = v[idx] > vm and not np.isnan(vm)
    gates['close_up'] = c[idx] > o[idx]
    hh60 = pd.Series(h).rolling(60).max().values[idx]
    gates['not_high'] = c[idx] < hh60 * 0.95 and not np.isnan(hh60)
    pct = (c[idx]/c[idx-1]-1) if idx > 0 else 0
    gates['not_limit'] = pct > -0.098
    return gates, all(gates.values())

def calc_lots(entry, stop):
    """以损定仓——R4产出"""
    dist = entry - stop
    if dist <= 0: return 0
    pct = dist / entry
    if pct < 0.01 or pct > 0.05: return 0
    lots = int(RISK_BUDGET // (dist * 100))
    if lots * entry * 100 > SINGLE_CAP:
        lots = int(SINGLE_CAP // (entry * 100))
    return max(0, lots)

class TailScalpEngine:
    def __init__(self, year):
        self.year = year
        self.df = pd.read_parquet(os.path.join(DATA_DIR, f'daily_{year}.parquet'))
        self.df = self.df.sort_values(['ts_code','trade_date'])
        self.dates = sorted(self.df['trade_date'].unique())
        self.cash = CAPITAL
        self.positions = []        # [{code, lots, entry, stop, buy_date}]
        self.closed_trades = []    # [{buy_date, sell_date, code, pnl, ret, win}]
        self.equity_curve = []

    def build_pool(self, date_str):
        """构建当日候选池——流动性+质量门槛"""
        today = self.df[self.df['trade_date'] == date_str]
        pool = today[today['amount'] >= MIN_AMOUNT].copy()
        if 'circ_mv' in pool.columns:
            pool = pool[pool['circ_mv'] >= MIN_CIRC_MV]
        return pool['ts_code'].unique()

    def sell_positions(self, date_str):
        """T+1日尾盘卖出所有持仓"""
        for pos in self.positions[:]:
            data = self.df[(self.df['ts_code'] == pos['code']) & (self.df['trade_date'] == date_str)]
            if len(data) == 0: continue
            sell_price = data.iloc[0]['close']
            pnl = (sell_price - pos['entry']) * pos['lots'] * 100
            ret = (sell_price - pos['entry']) / pos['entry']
            self.cash += pos['lots'] * pos['entry'] * 100 + pnl
            self.closed_trades.append({
                'buy_date': pos['buy_date'], 'sell_date': date_str,
                'code': pos['code'], 'lots': pos['lots'],
                'entry': pos['entry'], 'sell': sell_price,
                'pnl': pnl, 'ret': ret, 'win': pnl > 0
            })
            self.positions.remove(pos)

    def scan_signals(self, date_str):
        """扫描当日信号，返回最优候选"""
        if len(self.positions) >= 3:  # 最多同时3笔
            return None
        if self.cash < MIN_CASH:      # 保留最低现金
            return None

        pool = self.build_pool(date_str)
        best = None

        for code in pool:
            group = self.df[self.df['ts_code'] == code].sort_values('trade_date').reset_index(drop=True)
            mask = group['trade_date'] == date_str
            if not mask.any(): continue
            idx = group.index[mask][0]
            if idx < 61: continue

            gates, passed = check_gates(group, idx)
            if not passed: continue

            row = group.iloc[idx]
            if idx + 1 >= len(group): continue

            entry = row['close']
            stop_p = row['low'] * 0.99
            lots = calc_lots(entry, stop_p)
            if lots == 0: continue

            cost = lots * entry * 100
            if cost > self.cash - MIN_CASH: continue

            score = (row['close'] - stop_p) / row['close']  # 风险收益比
            if best is None or score > best['score']:
                best = {'score': score, 'code': code, 'lots': lots,
                       'entry': entry, 'stop': stop_p, 'cost': cost, 'gates': gates}

        return best

    def run(self):
        """主循环"""
        print(f"尾盘摸彩引擎 v1.1 | {self.year}年 | {len(self.dates)}交易日")
        for di, d in enumerate(self.dates):
            # 1. 卖出昨日持仓
            self.sell_positions(d)

            # 2. 扫描新信号
            signal = self.scan_signals(d)

            # 3. 执行买入
            if signal:
                self.cash -= signal['cost']
                self.positions.append({
                    'code': signal['code'], 'lots': signal['lots'],
                    'entry': signal['entry'], 'stop': signal['stop'],
                    'buy_date': d
                })
                if di % 50 == 0 or len(self.closed_trades) > 0:
                    print(f"  {d}: BUY {signal['code']} {signal['lots']}手@{signal['entry']:.2f} | 持仓{len(self.positions)} | 现金{self.cash:.0f} | 已完结{len(self.closed_trades)}笔")

        # 年末清仓
        if self.positions:
            last = self.dates[-1]
            self.sell_positions(last)

        self.report()

    def report(self):
        trades = self.closed_trades
        if not trades:
            print("  全年无交易")
            return

        n = len(trades)
        wr = sum(1 for t in trades if t['win']) / n * 100
        total_pnl = sum(t['pnl'] for t in trades)
        rets = [t['ret'] for t in trades]
        aw = np.mean([r for r in rets if r > 0]) * 100 if any(r > 0 for r in rets) else 0
        al = np.mean([r for r in rets if r <= 0]) * 100 if any(r <= 0 for r in rets) else 0
        wl = abs(aw / al) if al != 0 else 0

        # 最大回撤
        cum = 0; peak = 0; mdd = 0
        for t in trades:
            cum += t['pnl']
            peak = max(peak, cum)
            mdd = min(mdd, (cum - peak) / CAPITAL)

        print(f'\n{"="*50}')
        print(f'{self.year}年回测: {n}笔交易')
        print(f'  胜率: {wr:.1f}% | 总收益: {total_pnl:+.0f}元 ({total_pnl/CAPITAL*100:+.1f}%)')
        print(f'  最大回撤: {mdd*100:.1f}% | 盈亏比: {wl:.2f}')
        print(f'  平均盈: {aw:+.2f}% | 平均亏: {al:+.2f}%')
        print(f'{"="*50}')

if __name__ == '__main__':
    yr = sys.argv[1] if len(sys.argv) > 1 else '2025'
    engine = TailScalpEngine(yr)
    engine.run()
