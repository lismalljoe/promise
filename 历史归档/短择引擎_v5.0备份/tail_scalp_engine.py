# Promise 尾盘摸彩引擎 v1.5 [LEGACY — 规范引擎见 脚本工具/engine/]
# 集成韵衡风控底线 v5.0 | 2026-05-26
import pandas as pd, numpy as np, os, sys, warnings
warnings.filterwarnings('ignore')
from risk_control import RiskController, CAPITAL, MIN_CASH

DATA_DIR = r'D:\PromiseDB\tushare\daily'
MIN_AMOUNT = 50_000     #  Joe修正：日成交>5000万元（千元单位）
MIN_CIRC_MV = 200_000   #  Joe修正：流通市值>20亿（千元单位）
SINGLE_CAP = 5000        #  单只上限25%

# 热手/冷手（R5 盈丰+韵衡 | Joe审计: HOT2_WINS=6）
HOT1_WINS, HOT2_WINS = 3, 6
COLD1_LOSSES, COLD2_LOSSES = 2, 3
STOP_LOSSES = 4          # 连亏4笔停仓
STOP_DAYS = 5            # 停仓5个交易日

# 阶梯缩减（R5 韵衡）
LADDER = [(0.00, 1.0), (0.03, 0.75), (0.07, 0.50), (0.10, 0.0)]
LADDER_PERMANENT = 0.15

def check_gates(group, idx):
    """五道门禁——R2-R4调研验证"""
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

def calc_lots(entry, stop, risk_budget=400):
    """以损定仓——R4产出"""
    dist = entry - stop
    if dist <= 0: return 0
    pct = dist / entry
    if pct < 0.01 or pct > 0.05: return 0
    lots = int(risk_budget // (dist * 100))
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
        self.cum_pnl = 0          # 累计盈亏
        self.consec_wins = 0      # 连胜计数
        self.consec_losses = 0    # 连亏计数
        self.stop_until = None    # 停仓截止日期
        self.positions = []
        self.closed_trades = []
        self.prev_ladder_mult = 1.0  # 阶梯恢复逐级（韵衡G3）
        self.rc = RiskController()   # 韵衡 v5.0 风控底线

    def build_pool(self, date_str):
        """当日候选池——流动性+市值门槛（Joe修正阈值）"""
        today = self.df[self.df['trade_date'] == date_str]
        pool = today[today['amount'] >= MIN_AMOUNT].copy()
        if 'circ_mv' in pool.columns:
            pool = pool[pool['circ_mv'] >= MIN_CIRC_MV]
        return pool['ts_code'].unique()

    def get_risk_budget(self):
        """热手/冷手 + 阶梯缩减 → 最终风险预算（取两者下限）"""
        base = 400

        # 热手/冷手
        hand_mult = 1.0
        if self.consec_wins >= HOT2_WINS:   hand_mult = 1.50
        elif self.consec_wins >= HOT1_WINS: hand_mult = 1.25
        elif self.consec_losses >= COLD2_LOSSES: hand_mult = 0.50
        elif self.consec_losses >= COLD1_LOSSES: hand_mult = 0.75

        # 阶梯缩减
        loss_pct = abs(self.cum_pnl) / CAPITAL if self.cum_pnl < 0 else 0
        ladder_mult = 1.0
        for threshold, mult in sorted(LADDER, reverse=True):
            if loss_pct >= threshold:
                ladder_mult = mult
                break

        # 逐级恢复（韵衡G3）
        if self.prev_ladder_mult < 1.0 and ladder_mult > self.prev_ladder_mult:
            steps = [m for _, m in LADDER]
            prev_idx = steps.index(self.prev_ladder_mult)
            if ladder_mult not in steps or steps.index(ladder_mult) > prev_idx + 1:
                ladder_mult = steps[prev_idx + 1]
        self.prev_ladder_mult = ladder_mult

        budget = int(base * min(hand_mult, ladder_mult))
        return max(0, budget)

    def is_stopped(self, date_str):
        """停仓检查：连亏4笔停仓5天 / 永久关闭"""
        if self.cum_pnl <= -CAPITAL * LADDER_PERMANENT:
            return True
        if self.consec_losses >= STOP_LOSSES:
            if self.stop_until is None:
                self.stop_until = date_str
            return True
        if self.stop_until and date_str <= self.stop_until:
            return True
        # 停仓期满
        if self.stop_until and date_str > self.stop_until:
            self.stop_until = None
            self.consec_losses = 0
            return False
        return False

    def circuit_breaker(self):
        """组合熔断 -18% → 委托韵衡 v5.0 RiskController"""
        total_equity = CAPITAL + self.cum_pnl
        return not self.rc.check_circuit_breaker(total_equity)

    def _get_price(self, code, date_str):
        """获取指定股票在指定日期的收盘价（force_liquidate回调）"""
        data = self.df[(self.df['ts_code'] == code) & (self.df['trade_date'] == date_str)]
        if len(data) == 0:
            return None
        return data.iloc[0]['close']

    def sell_positions(self, date_str):
        """T+1尾盘卖出所有持仓"""
        for pos in self.positions[:]:
            data = self.df[(self.df['ts_code'] == pos['code']) & (self.df['trade_date'] == date_str)]
            if len(data) == 0: continue
            sell_price = data.iloc[0]['close']
            pnl = (sell_price - pos['entry']) * pos['lots'] * 100
            self.cash += pos['lots'] * pos['entry'] * 100 + pnl
            self.cum_pnl += pnl
            win = pnl > 0
            if win:
                self.consec_wins += 1
                self.consec_losses = 0
            else:
                self.consec_losses += 1
                self.consec_wins = 0
            self.closed_trades.append({
                'buy_date': pos['buy_date'], 'sell_date': date_str,
                'code': pos['code'], 'lots': pos['lots'],
                'entry': pos['entry'], 'sell': sell_price,
                'pnl': pnl, 'ret': (sell_price-pos['entry'])/pos['entry'], 'win': win
            })
            self.positions.remove(pos)

    def scan_signals(self, date_str):
        """扫描当日信号"""
        if self.cash < MIN_CASH:
            return None
        if self.stop_until and date_str <= self.stop_until:
            return None

        pool = self.build_pool(date_str)
        budget = self.get_risk_budget()
        if budget == 0:
            return None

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
            lots = calc_lots(entry, stop_p, budget)
            if lots == 0: continue

            cost = lots * entry * 100
            if cost > self.cash - MIN_CASH: continue

            score = (row['close'] - stop_p) / row['close']
            if best is None or score > best['score']:
                best = {'score': score, 'code': code, 'lots': lots, 'entry': entry, 'stop': stop_p, 'cost': cost, 'gates': gates}

        return best

    def run(self):
        print(f"尾盘摸彩引擎 v1.5 | {self.year}年 | {len(self.dates)}交易日")
        for di, d in enumerate(self.dates):
            # 1. 卖出昨日持仓（先卖，实现P&L后再判断熔断）
            self.sell_positions(d)

            # 2. 每日风控重置
            self.rc.reset_daily()

            # 3. 熔断检查（韵衡 v5.0: pre_trade_check内含，此处双重防护）
            total_equity = CAPITAL + self.cum_pnl
            if not self.rc.check_circuit_breaker(total_equity):
                print(f"  {d}: CIRCUIT BREAKER -18% | 累计PnL={self.cum_pnl:+.0f} | 权益={total_equity:.0f}")
                # 韵衡 v5.0: 熔断=强制清仓，不是简单break
                if self.positions:
                    proceeds, liquidated = self.rc.force_liquidate(
                        self.positions,
                        lambda code, dt: self._get_price(code, dt),
                        d
                    )
                    self.cash += proceeds
                    for liq in liquidated:
                        self.cum_pnl += liq['pnl']
                    self.positions.clear()
                    print(f"  → 强制清仓完成, {len(liquidated)}笔, 回收{proceeds:.0f}元")
                break

            # 4. 停仓检查
            if self.is_stopped(d):
                if di % 20 == 0 or self.stop_until == d:
                    print(f"  {d}: STOP(连亏{self.consec_losses}笔) | 持仓{len(self.positions)} | 累计PnL={self.cum_pnl:+.0f}")
                continue

            # 5. 扫描信号
            signal = self.scan_signals(d)

            # 6. 韵衡 v5.0 风控综合检查（一次性过6关）
            if signal:
                passed, results = self.rc.pre_trade_check(
                    signal, self.positions, self.cash, total_equity
                )
                if not passed:
                    # 记录每一项不通过的原因（调试/审计用）
                    rejections = [f"{name}" for name, ok, _ in results if not ok]
                    if di % 50 == 0:
                        print(f"  {d}: 风控拒绝 {signal['code']} → {', '.join(rejections)}")
                    signal = None  # 未通过=信号作废

            # 7. 执行买入
            if signal:
                self.cash -= signal['cost']
                self.positions.append({
                    'code': signal['code'], 'lots': signal['lots'],
                    'entry': signal['entry'], 'stop': signal['stop'], 'buy_date': d
                })
                self.rc.record_buy()  # R6计数
                if di % 50 == 0 or (di < len(self.dates)-1 and len(self.closed_trades) > 0):
                    pnl_str = f"累计PnL={self.cum_pnl:+.0f}" if self.cum_pnl != 0 else ""
                    print(f"  {d}: BUY {signal['code']} {signal['lots']}手@{signal['entry']:.2f} | 预算{budget} | {pnl_str}")

        # 年末清仓
        if self.positions:
            self.sell_positions(self.dates[-1])
        self.report()

    def report(self):
        trades = self.closed_trades
        if not trades:
            print(f"\n{self.year}年: 无交易")
            return
        n = len(trades)
        wr = sum(1 for t in trades if t['win']) / n * 100
        total = sum(t['pnl'] for t in trades)
        rets = [t['ret'] for t in trades]
        aw = np.mean([r for r in rets if r > 0])*100 if any(r>0 for r in rets) else 0
        al = np.mean([r for r in rets if r <= 0])*100 if any(r<=0 for r in rets) else 0
        wl = abs(aw/al) if al else 0
        cum = 0; peak = 0; mdd = 0
        for t in trades: cum += t['pnl']; peak = max(peak, cum); mdd = min(mdd, (cum-peak)/CAPITAL)
        print(f'\n{"="*50}')
        print(f'{self.year}年: {n}笔 | 胜率{wr:.1f}% | 总{total:+.0f}元({total/CAPITAL*100:+.1f}%)')
        print(f'  回撤{mdd*100:.1f}% | 盈亏比{wl:.2f}')
        print(f'{"="*50}')

if __name__ == '__main__':
    engine = TailScalpEngine(sys.argv[1] if len(sys.argv)>1 else '2025')
    engine.run()
