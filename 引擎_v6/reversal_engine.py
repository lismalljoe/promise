"""
Promise v6.0 反转价值回测引擎 (Reversal Value Engine v1.0)
==========================================================
基于R1终裁参数 | v6.0 R3.5 | 2026-05-26

策略：52周低点反转价值
对比组：PE 10-50分位选股（排除负PE）

核心参数（R1终裁）：
  - 选股：T日最低价 <= 过去252天最低价 x 105%
  - 持有期：40天（双月）/ 20天（月度）
  - 风控：风险预算800元/笔，止损-15%，连亏2次停1月，-15%总熔断
  - 门槛：PE>0，上市>1年，日成交>5000万，单行业<=30%

用法：
  python reversal_engine.py --year=2024 --hold=40
  python reversal_engine.py --all --hold=40
"""

import pandas as pd
import numpy as np
import os, sys, warnings, json
from datetime import datetime, timedelta
warnings.filterwarnings('ignore')

# ============================================================
# 全局配置
# ============================================================
DATA_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare'
DAILY_BASIC_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare\daily_basic'
INDUSTRY_PATH = r'D:\project\A股投资\数据\shenwan_industry.csv'
INITIAL_CAPITAL = 20_000
LOT_SIZE = 100

# 流动性门槛（Joe修正）
MIN_AMOUNT = 50_000        # 日成交额>5000万（千元单位）
MIN_TRADING_DAYS = 60      # 最少交易天数

# 风控参数（韵衡过渡方案，R1终裁）
RISK_BUDGET = 800          # 单笔风险上限
STOP_LOSS_PCT = 0.15       # 止损距离-15%
MAX_CONSEC_LOSSES = 2      # 连亏2次停仓
STOP_MONTHS = 1            # 停仓1个月
CAPITAL_DRAWDOWN_LIMIT = -0.15  # -15%总熔断
CASH_RESERVE = 0.20        # 最低现金20%
MAX_POSITIONS = 3          # 最大持仓数
SINGLE_CAP = 5000          # 单只上限25%
MAX_INDUSTRY_PCT = 0.30    # 单行业<=30%

# 反转价值参数
LOOKBACK_DAYS = 252
LOW_THRESHOLD = 1.05       # 52周低点x105%触发

# 手续费
COMMISSION = 0.0003        # 万3
STAMP_TAX = 0.0005         # 印花税万5（卖出）


def load_industry_data():
    """加载行业数据并返回ST代码集合、上市日期映射和行业映射"""
    df = pd.read_csv(INDUSTRY_PATH)
    st_codes = set(df[df['name'].str.contains('ST|退市', na=False)]['ts_code'].tolist())
    list_dates = {}
    code_to_industry = {}
    for _, row in df.iterrows():
        code_to_industry[row['ts_code']] = row['industry']
        try:
            list_dates[row['ts_code']] = datetime.strptime(str(row['list_date']), '%Y%m%d')
        except:
            pass
    return st_codes, list_dates, code_to_industry


# 全局加载行业数据（只需一次）
ST_CODES, LIST_DATES, CODE_TO_INDUSTRY = load_industry_data()


class ReversalEngine:
    """反转价值回测引擎"""

    def __init__(self, year, hold_period=40, mode='reversal', initial_capital=INITIAL_CAPITAL, peak_equity=None):
        self.year = year
        self.hold_period = hold_period
        self.mode = mode
        self.start_capital = initial_capital
        self._load_data()

        # 加载PE/PB数据（非反转模式）
        self.pe_pb_data = None
        if self.mode != 'reversal':
            self._load_daily_basic()

        # 状态变量
        self.cash = initial_capital
        self.positions = []
        self.closed_trades = []
        self.cum_pnl = initial_capital - INITIAL_CAPITAL  # 累计PnL，含上年利润
        self.peak_equity = peak_equity if peak_equity is not None else initial_capital
        self.consec_losses = 0
        self.stop_until = None
        self.meltdown = False

        # PE baseline预加载（仅2024年可用）
        self.pe_data = None
        if self.mode == 'pe_baseline' and self.year == 2024:
            pdf = pd.read_parquet(r'D:\project\A股投资\数据\A股全市场日线\a_share_daily_all.parquet')
            pdf = pdf[['date', 'code', 'peTTM', 'close', 'isST']].copy()
            # 转换code格式: 'sh.600000' -> '600000.SH'
            pdf['ts_code'] = pdf['code'].apply(
                lambda c: c.split('.')[1].upper() + '.' + c.split('.')[0].upper()
            )
            pdf['peTTM'] = pd.to_numeric(pdf['peTTM'], errors='coerce')
            self.pe_data = pdf

    def _load_data(self):
        """加载数据并预计算52周低点信号"""
        frames = []
        for y in [self.year - 1, self.year]:
            path = os.path.join(DATA_DIR, f'daily_{y}.parquet')
            if os.path.exists(path):
                frames.append(pd.read_parquet(path))
        if not frames:
            raise FileNotFoundError(f"No data found for year {self.year}")

        self.df = pd.concat(frames, ignore_index=True)
        self.df = self.df.sort_values(['ts_code', 'trade_date']).reset_index(drop=True)
        self.df['trade_date_str'] = self.df['trade_date'].astype(str)

        # 预计算：按股票分组后计算每行的252日滚动最低价
        # 分组并逐组计算，避免大DataFrame的groupby-transform内存峰值
        groups = dict(tuple(self.df.groupby('ts_code')))
        print(f"  Pre-computing 52-week lows for {len(groups)} stocks...", end=' ')
        processed = []
        for code, g in groups.items():
            if len(g) >= MIN_TRADING_DAYS:
                low_roll = g['low'].rolling(LOOKBACK_DAYS, min_periods=MIN_TRADING_DAYS)
                g = g.copy()
                g['low_52w'] = low_roll.min().values
                g['has_data'] = True
            else:
                g = g.copy()
                g['low_52w'] = np.nan
                g['has_data'] = False
            processed.append(g)
        self.df = pd.concat(processed, ignore_index=True)
        self.df['is_signal'] = (
            (self.df['low'] <= self.df['low_52w'] * LOW_THRESHOLD) &
            (self.df['low_52w'] > 0)
        )
        # 排除科创板(688)/创业板(300/301)/北交所(8) — 估值逻辑不同、波动特征不同
        board_code = self.df['ts_code'].str.split('.').str[0].str[:3]
        self.df.loc[board_code.isin(['688', '300', '301', '8']), 'is_signal'] = False
        print("done")

        # 交易日列表
        all_dates = sorted(self.df['trade_date'].unique())
        year_str = str(self.year)
        self.trade_dates = [d for d in all_dates if str(d).startswith(year_str)]
        self.all_dates = all_dates
        print(f"  Data: {len(self.df)} rows, {self.df['ts_code'].nunique()} stocks")
        print(f"  Trade dates ({self.year}): {len(self.trade_dates):} days")

    def _load_daily_basic(self):
        """加载并合并daily_basic PE/PB数据到主DataFrame"""
        basic_dir = DAILY_BASIC_DIR
        basic_files = sorted([f for f in os.listdir(basic_dir) if f.startswith(f'basic_{self.year}')])
        if not basic_files:
            print(f"  WARNING: 无{self.year}年daily_basic数据")
            return

        frames = []
        for bf in basic_files:
            df = pd.read_parquet(os.path.join(basic_dir, bf))
            df['trade_date'] = df['trade_date'].astype(str)
            frames.append(df)
        basic_all = pd.concat(frames, ignore_index=True)
        basic_all = basic_all[['ts_code', 'trade_date', 'pe', 'pb', 'dv_ratio']]

        # Merge into main df
        before = len(self.df)
        self.df = self.df.merge(basic_all, on=['ts_code', 'trade_date'], how='left')
        merged = self.df['pe'].notna().sum()
        print(f"  PE/PB loaded: {len(basic_all)} rows, merged={merged}/{before} ({merged/before*100:.0f}%)")

    def _is_st(self, code):
        return code in ST_CODES

    def _is_recent_ipo(self, code, date_str):
        if code not in LIST_DATES:
            return True
        try:
            td = datetime.strptime(str(date_str), '%Y%m%d')
            return (td - LIST_DATES[code]).days < 365
        except:
            return True

    def _get_industry(self, code):
        return CODE_TO_INDUSTRY.get(code, '未知')

    def _get_industry_exposure(self):
        exp = {}
        for p in self.positions:
            ind = p['industry']
            exp[ind] = exp.get(ind, 0) + p['cost']
        return exp

    def _check_industry_cap(self, code, cost):
        ind = self._get_industry(code)
        cur = self._get_industry_exposure()
        total = INITIAL_CAPITAL + self.cum_pnl
        return (cur.get(ind, 0) + cost) / total <= MAX_INDUSTRY_PCT

    def _select_reversal_value(self, date_str):
        """反转价值选股：52周低点附近"""
        rows = self.df[
            (self.df['trade_date'] == date_str) &
            (self.df['is_signal']) &
            (self.df['amount'] >= MIN_AMOUNT) &
            (self.df['close'] > 0)
        ].copy()
        if len(rows) == 0:
            return []

        rows = rows[~rows['ts_code'].isin(ST_CODES)].copy()
        rows['is_ipo'] = rows['ts_code'].apply(lambda c: self._is_recent_ipo(c, date_str))
        rows = rows[~rows['is_ipo']].copy()

        # 计算手数和成本
        rows['discount'] = (rows['low'] - rows['low_52w']) / rows['low_52w']
        rows['one_lot'] = rows['close'] * LOT_SIZE
        rows = rows[rows['one_lot'] <= SINGLE_CAP].copy()

        cash_avail = self.cash - INITIAL_CAPITAL * CASH_RESERVE
        rows['max_lots'] = 0
        for idx in rows.index:
            price = rows.at[idx, 'close']
            ol = rows.at[idx, 'one_lot']
            bl = max(1, RISK_BUDGET // (price * LOT_SIZE * STOP_LOSS_PCT))
            cl = SINGLE_CAP // ol
            al = int(cash_avail // ol)
            rows.at[idx, 'max_lots'] = max(1, min(bl, cl, al, 5))

        rows = rows[rows['max_lots'] >= 1].copy()
        rows['cost'] = rows['max_lots'] * rows['one_lot']

        # 排除已有持仓
        held = {p['code'] for p in self.positions}
        rows = rows[~rows['ts_code'].isin(held)].copy()

        # 按折价率绝对值排序
        rows['disc_abs'] = rows['discount'].abs()
        rows = rows.sort_values('disc_abs')

        cands = []
        for _, r in rows.head(20).iterrows():
            code = r['ts_code']
            if not self._check_industry_cap(code, r['cost']):
                continue
            cands.append({
                'code': code, 'price': r['close'],
                'low_52w': r['low_52w'], 'discount': r['discount'],
                'lots': int(r['max_lots']), 'cost': int(r['cost']),
                'industry': self._get_industry(code), 'amount': r['amount'],
            })
        return cands[:MAX_POSITIONS * 2]

    def _select_pe_baseline(self, date_str):
        """PE baseline选股：PE在10-50分位区间（仅2024年可用）"""
        if self.year != 2024:
            return []

        today = self.df[self.df['trade_date'] == date_str]
        if len(today) == 0:
            return []

        if self.pe_data is None:
            return []
        pe_date = pd.Timestamp(str(date_str))
        pe_today = self.pe_data[self.pe_data['date'] == pe_date]
        if len(pe_today) == 0:
            return []

        merged = today.merge(
            pe_today[['ts_code', 'peTTM']],
            on='ts_code', how='inner'
        )
        merged['peTTM'] = pd.to_numeric(merged['peTTM'], errors='coerce')
        merged = merged[merged['peTTM'] > 0].copy()
        if len(merged) < 100:
            return []

        lo = merged['peTTM'].quantile(0.10)
        hi = merged['peTTM'].quantile(0.50)
        valid = merged[(merged['peTTM'] >= lo) & (merged['peTTM'] <= hi)]

        cands = []
        for _, r in valid.nsmallest(10, 'peTTM').iterrows():
            code = r['ts_code']
            if self._is_st(code) or self._is_recent_ipo(code, date_str) or r['close'] <= 0:
                continue
            lots, cost = self._calc_lots(r['close'])
            if lots == 0:
                continue
            cands.append({
                'code': code, 'price': r['close'],
                'pe_ttm': r['peTTM'], 'lots': lots,
                'cost': cost, 'industry': self._get_industry(code),
            })
        return cands[:3]

    def _select_dual_low(self, date_str):
        """双低策略：PE低 + PB低"""
        rows = self.df[
            (self.df['trade_date'] == date_str) &
            (self.df['pe'] > 0) & (self.df['pe'] < 30) &
            (self.df['pb'] > 0) & (self.df['pb'] < 1.5) &
            (self.df['amount'] >= MIN_AMOUNT) &
            (self.df['close'] > 0)
        ].copy()
        if len(rows) < 5:
            return []
        rows = rows[~rows['ts_code'].isin(ST_CODES)].copy()
        rows['is_ipo'] = rows['ts_code'].apply(lambda c: self._is_recent_ipo(c, date_str))
        rows = rows[~rows['is_ipo']].copy()
        # 排除科创板(688)/创业板(300/301)/北交所(8)
        board_code = rows['ts_code'].str.split('.').str[0].str[:3]
        rows = rows[~board_code.isin(['688', '300', '301', '8'])].copy()
        # 双低分数：PE分位 + PB分位（越低越好）
        rows['pe_pct'] = rows['pe'].rank(pct=True)
        rows['pb_pct'] = rows['pb'].rank(pct=True)
        rows['dual_score'] = rows['pe_pct'] + rows['pb_pct']
        rows = rows.sort_values('dual_score')
        cands = []
        for _, r in rows.head(20).iterrows():
            code = r['ts_code']
            lots, cost = self._calc_lots(r['close'])
            if lots == 0:
                continue
            if not self._check_industry_cap(code, cost):
                continue
            cands.append({
                'code': code, 'price': r['close'],
                'pe': r['pe'], 'pb': r['pb'],
                'lots': lots, 'cost': cost,
                'industry': self._get_industry(code),
            })
        return cands[:MAX_POSITIONS * 2]

    def _select_deep_value(self, date_str):
        """深度价值：PE<15 + PB<1.5"""
        rows = self.df[
            (self.df['trade_date'] == date_str) &
            (self.df['pe'] > 0) & (self.df['pe'] < 15) &
            (self.df['pb'] > 0) & (self.df['pb'] < 1.5) &
            (self.df['amount'] >= MIN_AMOUNT) &
            (self.df['close'] > 0)
        ].copy()
        if len(rows) < 3:
            return []
        rows = rows[~rows['ts_code'].isin(ST_CODES)].copy()
        rows['is_ipo'] = rows['ts_code'].apply(lambda c: self._is_recent_ipo(c, date_str))
        rows = rows[~rows['is_ipo']].copy()
        # 排除科创板(688)/创业板(300/301)/北交所(8)
        board_code = rows['ts_code'].str.split('.').str[0].str[:3]
        rows = rows[~board_code.isin(['688', '300', '301', '8'])].copy()
        # PE升序排列（越便宜越好），PB作为辅助
        rows = rows.sort_values(['pe', 'pb'])
        cands = []
        for _, r in rows.head(20).iterrows():
            code = r['ts_code']
            lots, cost = self._calc_lots(r['close'])
            if lots == 0:
                continue
            if not self._check_industry_cap(code, cost):
                continue
            cands.append({
                'code': code, 'price': r['close'],
                'pe': r['pe'], 'pb': r['pb'],
                'lots': lots, 'cost': cost,
                'industry': self._get_industry(code),
            })
        return cands[:MAX_POSITIONS * 2]

    def _select_pb_below_1(self, date_str):
        """破净策略：PB<1"""
        rows = self.df[
            (self.df['trade_date'] == date_str) &
            (self.df['pb'] > 0) & (self.df['pb'] < 1) &
            (self.df['pe'] > 0) &
            (self.df['amount'] >= MIN_AMOUNT) &
            (self.df['close'] > 0)
        ].copy()
        if len(rows) < 3:
            return []
        rows = rows[~rows['ts_code'].isin(ST_CODES)].copy()
        rows['is_ipo'] = rows['ts_code'].apply(lambda c: self._is_recent_ipo(c, date_str))
        rows = rows[~rows['is_ipo']].copy()
        # 排除科创板(688)/创业板(300/301)/北交所(8)
        board_code = rows['ts_code'].str.split('.').str[0].str[:3]
        rows = rows[~board_code.isin(['688', '300', '301', '8'])].copy()
        # PB升序 + 成交额降序（确保流动性）
        rows = rows.sort_values(['pb', 'amount'], ascending=[True, False])
        cands = []
        for _, r in rows.head(20).iterrows():
            code = r['ts_code']
            lots, cost = self._calc_lots(r['close'])
            if lots == 0:
                continue
            if not self._check_industry_cap(code, cost):
                continue
            cands.append({
                'code': code, 'price': r['close'],
                'pe': r['pe'], 'pb': r['pb'],
                'lots': lots, 'cost': cost,
                'industry': self._get_industry(code),
            })
        return cands[:MAX_POSITIONS * 2]

    def _calc_lots(self, price):
        one_lot = price * LOT_SIZE
        if one_lot > SINGLE_CAP:
            return 0, 0
        bl = RISK_BUDGET // (price * LOT_SIZE * STOP_LOSS_PCT)
        cl = SINGLE_CAP // one_lot
        al = int((self.cash - INITIAL_CAPITAL * CASH_RESERVE) // one_lot)
        lots = max(1, min(bl, cl, al, 5))
        return lots, lots * one_lot

    def _buy(self, signal, date_str):
        if len(self.positions) >= MAX_POSITIONS:
            return False
        if signal['cost'] > self.cash - INITIAL_CAPITAL * CASH_RESERVE:
            return False
        if not self._check_industry_cap(signal['code'], signal['cost']):
            return False
        self.positions.append({
            'code': signal['code'], 'lots': signal['lots'],
            'entry': signal['price'], 'cost': signal['cost'],
            'buy_date': date_str, 'industry': signal['industry'],
            'stop_price': signal['price'] * (1 - STOP_LOSS_PCT),
        })
        self.cash -= signal['cost']
        return True

    def _sell(self, pos, date_str):
        data = self.df[(self.df['ts_code'] == pos['code']) & (self.df['trade_date'] == date_str)]
        if len(data) == 0:
            return False
        sell_price = data.iloc[0]['close']
        sell_amt = pos['lots'] * LOT_SIZE * sell_price
        net = sell_amt - sell_amt * COMMISSION - sell_amt * STAMP_TAX
        pnl = net - pos['cost']

        hold = self._count_trading_days(pos['buy_date'], date_str)
        self.closed_trades.append({
            'buy_date': pos['buy_date'], 'sell_date': date_str,
            'code': pos['code'], 'lots': pos['lots'],
            'entry': pos['entry'], 'sell': sell_price,
            'pnl': pnl, 'ret': (sell_price - pos['entry']) / pos['entry'],
            'hold_days': hold, 'industry': pos['industry'],
            'stop_hit': sell_price <= pos['stop_price'], 'win': pnl > 0,
        })
        self.cash += net
        self.cum_pnl += pnl
        if pnl > 0:
            self.consec_losses = 0
        else:
            self.consec_losses += 1
        self.positions.remove(pos)
        return True

    def _count_trading_days(self, buy, sell):
        try:
            bi = self.all_dates.index(buy)
            si = self.all_dates.index(sell)
            if bi >= 0 and si > bi:
                return si - bi
        except ValueError:
            pass
        return 0

    def _liquidate_all(self, reason):
        if not self.positions:
            return
        for p in self.positions[:]:
            self._sell(p, self.trade_dates[-1])

    def _check_meltdown(self):
        """总熔断检查：从峰值回撤-15%强制空仓。触发后重置peak，允许次年恢复。"""
        total = INITIAL_CAPITAL + self.cum_pnl
        self.peak_equity = max(self.peak_equity, total)
        dd = (total - self.peak_equity) / self.peak_equity
        if dd <= CAPITAL_DRAWDOWN_LIMIT and not self.meltdown:
            self.meltdown = True
            self._liquidate_all("熔断")
            # 重置峰值为清算后权益，避免永久锁死（韵衡R3发现）
            self.peak_equity = total
            return True
        return self.meltdown

    def _check_stop(self, date_str):
        if self.meltdown:
            return True
        if self.consec_losses >= MAX_CONSEC_LOSSES:
            if self.stop_until is None:
                sd = datetime.strptime(str(date_str), '%Y%m%d') + timedelta(days=30)
                self.stop_until = sd.strftime('%Y%m%d')
                print(f"  >>> STOP: 连亏{self.consec_losses}次, 停仓至{self.stop_until}")
            return True
        if self.stop_until and str(date_str) <= self.stop_until:
            return True
        if self.stop_until and str(date_str) > self.stop_until:
            self.stop_until = None
            self.consec_losses = 0
        return False

    def _check_stop_loss(self, date_str):
        for p in self.positions[:]:
            data = self.df[(self.df['ts_code'] == p['code']) & (self.df['trade_date'] == date_str)]
            if len(data) == 0:
                continue
            if data.iloc[0]['close'] <= p['stop_price']:
                self._sell(p, date_str)

    def _check_maturity_sell(self, date_str):
        for p in self.positions[:]:
            if self._count_trading_days(p['buy_date'], date_str) >= self.hold_period:
                self._sell(p, date_str)

    def run(self):
        mode_names = {
            'reversal': '反转价值(52周低点)',
            'dual_low': '双低(PE<30+PB<1.5)',
            'deep_value': '深度价值(PE<15+PB<1.5)',
            'pb_below_1': '破净(PB<1)',
            'pe_baseline': 'PE对比组',
        }
        mode_name = mode_names.get(self.mode, self.mode)
        print(f"\n{'='*60}")
        print(f"反转价值引擎 v1.0 | {self.year}年 | HOLD={self.hold_period}天 | {mode_name}")
        print(f"{'='*60}")

        selectors = {
            'reversal': self._select_reversal_value,
            'dual_low': self._select_dual_low,
            'deep_value': self._select_deep_value,
            'pb_below_1': self._select_pb_below_1,
            'pe_baseline': self._select_pe_baseline,
        }
        selector = selectors.get(self.mode, self._select_reversal_value)

        for di, d in enumerate(self.trade_dates):
            if di % 50 == 0:
                print(f"  进度: {di}/{len(self.trade_dates)} 累计PnL={self.cum_pnl:+.0f}")

            self._check_stop_loss(d)
            self._check_maturity_sell(d)

            if self._check_meltdown() or self._check_stop(d):
                continue

            if len(self.positions) < MAX_POSITIONS:
                cands = selector(d)
                for c in cands[:MAX_POSITIONS - len(self.positions)]:
                    if self._buy(c, d):
                        if di % 50 == 0:
                            print(f"  {d}: BUY {c['code']} {c['lots']}手@{c['price']:.2f} | {c.get('industry','')}")
                        break

        if self.positions:
            self._liquidate_all("年末清仓")
        return self._report()

    def _report(self):
        t = self.closed_trades
        if not t:
            print(f"\n{self.year}年: 无交易")
            return None

        wins = [x for x in t if x['win']]
        losses = [x for x in t if not x['win']]
        wr = len(wins) / len(t) * 100
        total_pnl = sum(x['pnl'] for x in t)
        ret_pct = total_pnl / self.start_capital * 100
        avg_win = np.mean([x['ret'] for x in wins]) * 100 if wins else 0
        avg_loss = np.mean([x['ret'] for x in losses]) * 100 if losses else 0
        pf = abs(sum(x['pnl'] for x in wins)) / abs(sum(x['pnl'] for x in losses)) if losses else float('inf')

        cum, peak, mdd = 0, 0, 0
        for x in t:
            cum += x['pnl']
            peak = max(peak, cum)
            dd = (cum - peak) / INITIAL_CAPITAL
            mdd = min(mdd, dd)

        print(f'\n{"="*60}')
        print(f'{self.year}年 (HOLD={self.hold_period}天, {self.mode})')
        print(f'{"="*60}')
        print(f'  交易笔数:    {len(t)}')
        print(f'  胜率:        {wr:.1f}%')
        print(f'  总盈亏:      {total_pnl:+.0f}元 ({ret_pct:+.2f}%)')
        print(f'  平均盈利:    {avg_win:+.2f}% | 平均亏损: {avg_loss:+.2f}%')
        print(f'  盈亏比:      {abs(avg_win/avg_loss) if avg_loss else float("inf"):.2f}')
        print(f'  利润因子:    {pf:.2f}')
        print(f'  最大回撤:    {mdd*100:.2f}%')
        print(f'  平均持有:    {np.mean([x["hold_days"] for x in t]):.0f}天')
        print(f'  止损触发:    {sum(1 for x in t if x.get("stop_hit"))}次')
        print(f'{":.>60s"}')

        return {
            'year': self.year, 'hold_period': self.hold_period,
            'mode': self.mode, 'trades': len(t),
            'win_rate': round(wr, 1), 'total_pnl': round(total_pnl),
            'return_pct': round(ret_pct, 2),
            'avg_win': round(avg_win, 2), 'avg_loss': round(avg_loss, 2),
            'profit_factor': round(pf, 2),
            'max_drawdown': round(mdd * 100, 2),
            'avg_hold_days': round(np.mean([x['hold_days'] for x in t])),
            'stop_hits': sum(1 for x in t if x.get('stop_hit')),
        }


def run_multi_year(start=2012, end=2025, hold=40, mode='reversal'):
    results = []
    capital = INITIAL_CAPITAL
    peak = INITIAL_CAPITAL
    for y in range(start, end + 1):
        try:
            e = ReversalEngine(y, hold_period=hold, mode=mode,
                             initial_capital=capital, peak_equity=peak)
            r = e.run()
            if r:
                results.append(r)
                capital = capital + r['total_pnl']
                peak = max(peak, capital)
        except Exception as ex:
            print(f"\n  ERROR {y}: {ex}")
            import traceback
            traceback.print_exc()
    return results


def print_summary(results):
    if not results:
        return
    h = results[0]['hold_period']
    m = results[0]['mode']
    print(f'\n{"="*70}')
    print(f'全量回测汇总 ({len(results)}年) | HOLD={h}天 | {m}')
    print(f'{"="*70}')
    print(f'{"年份":>6} {"交易":>5} {"胜率":>7} {"总盈亏":>10} {"收益率":>8} {"最大回撤":>8} {"盈亏比":>6} {"利润因子":>6}')
    print(f'-'*70)

    total_pnl = 0
    wr_list, dd_list = [], []
    for r in results:
        print(f'  {r["year"]:>6} {r["trades"]:>5} {r["win_rate"]:>6.1f}% {r["total_pnl"]:>+9.0f} {r["return_pct"]:>+7.2f}% {r["max_drawdown"]:>7.2f}% {abs(r["avg_win"]/r["avg_loss"]) if r["avg_loss"] else 0:>5.2f} {r["profit_factor"]:>6.2f}')
        total_pnl += r['total_pnl']
        wr_list.append(r['win_rate'])
        dd_list.append(r['max_drawdown'])

    final_equity = INITIAL_CAPITAL + total_pnl
    total_ret = total_pnl / INITIAL_CAPITAL * 100
    n_years = len(results)
    cagr = (pow(final_equity / INITIAL_CAPITAL, 1 / n_years) - 1) * 100 if n_years > 0 else 0
    print(f'-'*70)
    print(f'  {"合计":>6} {sum(r["trades"] for r in results):>5} {np.mean(wr_list):>6.1f}% {total_pnl:>+9.0f} {total_ret:>+7.2f}% {min(dd_list):>7.2f}%')
    print(f'  CAGR: {cagr:+.2f}%  |  终值: {final_equity:.0f}元')
    print(f'{"="*70}')
    return results


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('--year', type=int)
    p.add_argument('--all', action='store_true')
    p.add_argument('--hold', type=int, default=40)
    p.add_argument('--mode', default='reversal', choices=['reversal', 'pe_baseline', 'dual_low', 'deep_value', 'pb_below_1'])
    a = p.parse_args()

    if a.year:
        ReversalEngine(a.year, hold_period=a.hold, mode=a.mode).run()
    elif a.all:
        r = run_multi_year(2012, 2025, hold=a.hold, mode=a.mode)
        print_summary(r)
        out = f'reversal_results_hold{a.hold}_{a.mode}.json'
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
        print(f'\n结果已保存: {out}')
    else:
        p.print_help()
