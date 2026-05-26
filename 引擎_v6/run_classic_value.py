"""
线路A：经典价值投资 Phase 1 回测引擎
=====================================
基于锦言线路A方案（2026-05-27）

核心逻辑：
  每年5月第1个交易日换仓
  选股：PE<行业中位数 + PB<1.5 + circ_mv>50亿 + 排除暴跌股
  评分：估值折扣分 = (行业PE中位数 - 个股PE) / 行业PE中位数 x 100
  持有：前3-5只，同行业最多1只，持有一年
  风控：无个股止损，组合-15%总熔断

Phase 1（简化版）：无ROE/负债率/现金流质量过滤
  - 替代筛选用：峰值跌幅<50% + 流通市值>50亿

用法：
  python run_classic_value.py              # 全量回测（默认n_hold=3）
  python run_classic_value.py --n_hold=5   # 5只分散
  python run_classic_value.py --single_year=2024  # 单年验证
"""

import pandas as pd
import numpy as np
import os, sys, json, math, argparse
from datetime import datetime, timedelta

# ============================================================
# 配置
# ============================================================
DAILY_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare'
BASIC_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare\daily_basic'
INDUSTRY_PATH = r'D:\project\A股投资\数据\shenwan_industry.csv'
STOCK_LIST_PATH = r'D:\project\A股投资\数据\A股全市场日线\meta\stock_list.csv'

INITIAL_CAPITAL = 20_000
COMMISSION = 0.0003
STAMP_TAX = 0.0005
MIN_COMMISSION = 5  # 最低佣金5元

# 风控
CAPITAL_DRAWDOWN_LIMIT = -0.15  # -15%总熔断

# 选股参数
PE_MIN = 0                # 排除负PE
PE_MAX = 500              # 排除极端值
CIRC_MV_MIN = 500_000     # 流通市值>50亿（万元单位）
PB_MAX = 1.5              # PB<1.5
N_HOLD_DEFAULT = 3        # 默认持有3只
MAX_PER_INDUSTRY = 1      # 同一行业最多1只
MAX_PRICE_PER_HAND = 5000 # 1手金额<5,000元
MIN_CANDIDATES = 3        # 最少候选数，否则减少持有
YEAR_RETURN_MIN = -0.50   # 过去1年跌幅不超过-50%

# 排除板块前缀
EXCLUDE_PREFIXES = ['688', '300', '301', '8']

# ============================================================
# 数据加载
# ============================================================

def load_industry_data():
    """加载行业分类数据"""
    df = pd.read_csv(INDUSTRY_PATH)
    st_codes = set(df[df['name'].str.contains('ST|退市', na=False)]['ts_code'].tolist())
    code_to_industry = {}
    for _, row in df.iterrows():
        code_to_industry[row['ts_code']] = row['industry']
    return st_codes, code_to_industry


def load_listing_dates():
    """加载上市日期映射"""
    df = pd.read_csv(STOCK_LIST_PATH)
    listing = {}
    for _, row in df.iterrows():
        # code format: sh.600000 -> 600000.SH
        parts = row['code'].split('.')
        if len(parts) == 2:
            ts_code = parts[1].upper() + '.' + parts[0].upper()
            listing[ts_code] = row['ipo_date']
    return listing


def get_all_trade_dates(start_year, end_year):
    """获取所有交易日列表（仅从OHLCV数据读取）"""
    all_dates = set()
    for y in range(start_year, end_year + 1):
        path = os.path.join(DAILY_DIR, f'daily_{y}.parquet')
        if os.path.exists(path):
            # 仅读取trade_date列以加速
            df = pd.read_parquet(path, columns=['trade_date'])
            all_dates.update(df['trade_date'].astype(str).unique())
    return sorted(all_dates)


def get_rebalance_dates(all_trade_dates, start_year=2012, end_year=2025):
    """
    获取每年5月第1个交易日。
    之所以选5月：A股年报强制4月底前披露完毕，5月数据最新。
    """
    rebalance_dates = []
    for y in range(start_year, end_year + 1):
        # 找5月的第1个交易日
        may_dates = [d for d in all_trade_dates if d.startswith(f'{y}05')]
        if may_dates:
            rebalance_dates.append(may_dates[0])
        else:
            # 如果5月第1天不是交易日，找5月最近的交易日
            may_candidates = [d for d in all_trade_dates if f'{y}05' <= d <= f'{y}06']
            if may_candidates:
                rebalance_dates.append(may_candidates[0])
    return rebalance_dates


def load_pe_data(date_str):
    """加载指定日期的PE/PB/流通市值数据"""
    path = os.path.join(BASIC_DIR, f'basic_{date_str}.parquet')
    if not os.path.exists(path):
        return None
    df = pd.read_parquet(path)
    df['trade_date'] = df['trade_date'].astype(str)
    df['pe'] = pd.to_numeric(df['pe'], errors='coerce')
    df['pb'] = pd.to_numeric(df['pb'], errors='coerce')
    df['circ_mv'] = pd.to_numeric(df['circ_mv'], errors='coerce')
    return df


def load_ohlc_for_year(year):
    """加载指定年份的OHLCV数据"""
    path = os.path.join(DAILY_DIR, f'daily_{year}.parquet')
    if not os.path.exists(path):
        return None
    df = pd.read_parquet(path)
    df['trade_date'] = df['trade_date'].astype(str)
    return df


def load_ohlc_range(start_date, end_date):
    """加载日期范围内的OHLCV数据"""
    start_year = int(start_date[:4])
    end_year = int(end_date[:4])
    frames = []
    for y in range(start_year, end_year + 1):
        df = load_ohlc_for_year(y)
        if df is not None:
            frames.append(df)
    if not frames:
        return None
    ohlc = pd.concat(frames, ignore_index=True)
    ohlc = ohlc[(ohlc['trade_date'] >= start_date) & (ohlc['trade_date'] <= end_date)]
    return ohlc


# ============================================================
# 经典价值引擎
# ============================================================

class ClassicValueEngine:
    """经典价值投资回测引擎（Phase 1：简化版）"""

    def __init__(self, start_year=2012, end_year=2025, n_hold=N_HOLD_DEFAULT, disable_meltdown=False):
        self.start_year = start_year
        self.end_year = end_year
        self.n_hold = n_hold
        self.disable_meltdown = disable_meltdown

        # 加载行业和上市日期数据
        print('Loading industry data...', end=' ')
        self.st_codes, self.code_to_industry = load_industry_data()
        self.listing_dates = load_listing_dates()
        print(f'{len(self.code_to_industry)} stocks with industry, '
              f'{len(self.st_codes)} ST codes')

        # 获取交易日历和再平衡日
        print('Getting trade calendar...', end=' ')
        self.all_dates = get_all_trade_dates(start_year, end_year)
        self.rebalance_dates = get_rebalance_dates(self.all_dates, start_year, end_year)
        print(f'{len(self.rebalance_dates)} dates '
              f'({self.rebalance_dates[0]} ~ {self.rebalance_dates[-1]})')

        # 惰性OHLCV缓存（按需加载）
        self.ohlc_cache = {}

    def _get_ohlc(self, year):
        """按需加载OHLCV数据（缓存）"""
        if year not in self.ohlc_cache:
            df = load_ohlc_for_year(year)
            self.ohlc_cache[year] = df
        return self.ohlc_cache[year]

    def _is_excluded_board(self, ts_code):
        """检查是否属于排除板块"""
        prefix = ts_code.split('.')[0][:3]
        # '8'开头情况（北交所）可能是单字符匹配
        for p in EXCLUDE_PREFIXES:
            if prefix.startswith(p):
                return True
        return False

    def _is_st(self, ts_code):
        return ts_code in self.st_codes

    def _is_recent_ipo(self, ts_code, date_str):
        """检查是否上市不满1年"""
        ipo = self.listing_dates.get(ts_code)
        if ipo is None:
            return True  # 未知上市日期→视为次新（保守）
        try:
            td = datetime.strptime(date_str, '%Y%m%d')
            ipo_date = datetime.strptime(str(ipo), '%Y-%m-%d')
            return (td - ipo_date).days < 365
        except:
            return True

    def _get_industry(self, ts_code):
        return self.code_to_industry.get(ts_code, '未知')

    def _calc_1yr_returns_batch(self, codes, current_date):
        """
        批量计算股票过去1年的涨跌幅。
        用OHLCV数据向量化计算。
        返回dict: {ts_code: return_pct}
        """
        current = datetime.strptime(current_date, '%Y%m%d')
        past = current - timedelta(days=370)
        past_str = past.strftime('%Y%m%d')

        # 找过去约252个交易日的日期
        close_dates = [d for d in self.all_dates if past_str <= d <= current_date]
        if len(close_dates) < 2:
            return {}

        current_dt = current_date
        # 过去日期：往前找约252个交易日
        idx = len(close_dates) - 1
        target_idx = max(0, idx - 252)
        past_dt = close_dates[target_idx]

        # 加载需要的数据
        current_year = int(current_dt[:4])
        past_year = int(past_dt[:4])

        # 当前价格
        df_c = self._get_ohlc(current_year)
        if df_c is None:
            return {}
        current_prices = df_c[(df_c['trade_date'] == current_dt) & (df_c['ts_code'].isin(codes))]
        current_prices = current_prices[['ts_code', 'close']].set_index('ts_code')['close']

        # 过去价格
        df_p = self._get_ohlc(past_year)
        if df_p is None:
            return {}
        past_prices = df_p[(df_p['trade_date'] == past_dt) & (df_p['ts_code'].isin(codes))]
        past_prices = past_prices[['ts_code', 'close']].set_index('ts_code')['close']

        # 合并计算
        result = {}
        for code in codes:
            cp = current_prices.get(code)
            pp = past_prices.get(code)
            if cp is not None and pp is not None and pp > 0:
                result[code] = (cp - pp) / pp
            else:
                result[code] = 0.0  # 数据不足=不排除
        return result

    def _calc_industry_pe_median(self, pe_df):
        """计算各行业PE中位数"""
        # 合并行业信息
        pe_df['industry'] = pe_df['ts_code'].map(self.code_to_industry)
        # 排除未知行业和PE无效的
        valid = pe_df[(pe_df['industry'] != '未知') & (pe_df['pe'].notna()) & (pe_df['pe'] > 0) & (pe_df['pe'] < PE_MAX)]
        # 按行业计算PE中位数
        industry_medians = valid.groupby('industry')['pe'].median().to_dict()
        return industry_medians

    def _get_candidates(self, date_str):
        """
        获取指定换仓日的候选股票列表。
        返回：候选DataFrame（含ts_code、pe、估值折扣分等）
        """
        # 1. 加载PE/PB数据
        pe_df = load_pe_data(date_str)
        if pe_df is None or len(pe_df) == 0:
            print(f'    WARNING: 无{date_str}PE数据')
            return pd.DataFrame()

        # 2. 基础排除
        # 排除板块
        pe_df = pe_df[~pe_df['ts_code'].apply(self._is_excluded_board)].copy()
        # 排除ST
        pe_df = pe_df[~pe_df['ts_code'].apply(self._is_st)].copy()
        # 排除次新
        pe_df = pe_df[~pe_df['ts_code'].apply(lambda c: self._is_recent_ipo(c, date_str))].copy()
        # 排除PE无效或非正
        pe_df = pe_df[pe_df['pe'].notna() & (pe_df['pe'] > PE_MIN) & (pe_df['pe'] < PE_MAX)].copy()
        # 排除PB无效或>=1.5
        pe_df = pe_df[pe_df['pb'].notna() & (pe_df['pb'] > 0) & (pe_df['pb'] < PB_MAX)].copy()
        # 排除流通市值<50亿
        pe_df = pe_df[pe_df['circ_mv'].notna() & (pe_df['circ_mv'] >= CIRC_MV_MIN)].copy()

        if len(pe_df) == 0:
            return pd.DataFrame()

        # 3. 行业PE中位数
        industry_medians = self._calc_industry_pe_median(pe_df)
        pe_df['industry'] = pe_df['ts_code'].map(self.code_to_industry)
        pe_df = pe_df[pe_df['industry'] != '未知'].copy()

        # 4. PE < 行业中位数
        pe_df['industry_pe_median'] = pe_df['industry'].map(industry_medians)
        pe_df = pe_df[pe_df['industry_pe_median'].notna()].copy()
        pe_df = pe_df[pe_df['pe'] < pe_df['industry_pe_median']].copy()

        if len(pe_df) == 0:
            return pd.DataFrame()

        # 5. 过去1年跌幅检查（批量计算）
        codes_list = pe_df['ts_code'].tolist()
        print(f'    Calculating 1yr returns for {len(codes_list)} stocks...', end=' ')
        year_returns = self._calc_1yr_returns_batch(codes_list, date_str)
        pe_df['1yr_return'] = pe_df['ts_code'].map(year_returns)
        before = len(pe_df)
        pe_df = pe_df[pe_df['1yr_return'] >= YEAR_RETURN_MIN].copy()
        print(f'{before - len(pe_df)} excluded by 1yr return < -50%')

        if len(pe_df) == 0:
            return pd.DataFrame()

        # 6. 综合评分
        pe_df['value_score'] = (pe_df['industry_pe_median'] - pe_df['pe']) / pe_df['industry_pe_median'] * 100
        pe_df['value_score'] = pe_df['value_score'].clip(0)  # 非负

        # 7. 价格约束：1手金额<5,000元
        ohlc_year = int(date_str[:4])
        daily = self._get_ohlc(ohlc_year)
        if daily is not None:
            today = daily[daily['trade_date'] == date_str][['ts_code', 'close']]
            pe_df = pe_df.merge(today, on='ts_code', how='left')
            pe_df = pe_df[pe_df['close'].notna()].copy()
            pe_df['hand_cost'] = pe_df['close'] * 100  # 1手=100股
            pe_df = pe_df[pe_df['hand_cost'] <= MAX_PRICE_PER_HAND].copy()
            pe_df = pe_df.sort_values('value_score', ascending=False)
        else:
            pe_df = pe_df.sort_values('value_score', ascending=False)

        return pe_df

    def _select_top(self, candidates_df):
        """
        从候选池中选择最终持仓。
        约束：同行业最多1只，优先高分。
        返回：选中的ts_code列表
        """
        selected = []
        industries_used = set()

        for _, row in candidates_df.iterrows():
            ind = row['industry']
            if ind in industries_used:
                continue
            selected.append(row['ts_code'])
            industries_used.add(ind)
            if len(selected) >= self.n_hold:
                break

        return selected

    def run_single_year(self, year):
        """运行单年回测（验证用）"""
        for i, rd in enumerate(self.rebalance_dates):
            if rd.startswith(str(year)):
                return self._run_year(i)
        return None

    def _load_price(self, ts_code, date_str):
        """获取某只股票在某日的收盘价（惰性加载）"""
        year = int(date_str[:4])
        df = self._get_ohlc(year)
        if df is None:
            return None
        row = df[(df['ts_code'] == ts_code) & (df['trade_date'] == date_str)]
        if len(row) > 0:
            return row['close'].values[0]
        return None

    def _run_year(self, rebalance_idx):
        """
        运行单次换仓周期（从买入到次年换仓）。
        返回dict：买入股票、持有期回测等
        """
        if rebalance_idx >= len(self.rebalance_dates) - 1:
            return None

        buy_date = self.rebalance_dates[rebalance_idx]
        sell_date = self.rebalance_dates[rebalance_idx + 1]
        year_label = buy_date[:4]

        # 获取候选
        candidates = self._get_candidates(buy_date)
        if len(candidates) == 0:
            return {
                'year': int(year_label),
                'trades': 0,
                'candidates': 0,
                'total_pnl': 0,
                'return_pct': 0.0,
                'status': '空仓(无候选)',
            }

        # 选入
        selected_codes = self._select_top(candidates)
        selected_df = candidates[candidates['ts_code'].isin(selected_codes)]
        n_selected = len(selected_codes)

        if n_selected == 0:
            return {
                'year': int(year_label),
                'trades': 0,
                'candidates': len(candidates),
                'total_pnl': 0,
                'return_pct': 0.0,
                'status': '空仓(无合格)',
            }

        # 等权分配资金
        positions = []
        for code in selected_codes:
            row = selected_df[selected_df['ts_code'] == code].iloc[0]
            close_price = row.get('close', 0)
            if close_price <= 0:
                continue
            # 计算整手数
            alloc = INITIAL_CAPITAL / n_selected
            shares = int(alloc / close_price / 100) * 100
            if shares == 0:
                shares = 100  # 至少买1手
            # 实际买入金额
            cost = shares * close_price
            comm_buy = max(cost * COMMISSION, MIN_COMMISSION)

            positions.append({
                'ts_code': code,
                'industry': row['industry'],
                'pe': row['pe'],
                'pb': row['pb'],
                'value_score': row['value_score'],
                'buy_date': buy_date,
                'buy_price': float(close_price),
                'shares': int(shares),
                'cost': float(cost),
                'commission_buy': float(comm_buy),
            })

        if not positions:
            return {
                'year': int(year_label),
                'trades': 0,
                'candidates': len(candidates),
                'selected': n_selected,
                'win_rate': 0,
                'total_pnl': 0,
                'return_pct': 0.0,
                'status': '空仓(价格超限)',
            }
        trades = []
        total_pnl = 0
        total_buy_cost = sum(p['cost'] for p in positions) + sum(p['commission_buy'] for p in positions)

        for pos in positions:
            sell_price = self._load_price(pos['ts_code'], sell_date)
            if sell_price is None:
                # 卖出日无数据（可能已退市），用买入前最近价格
                for d in self.all_dates:
                    if d > buy_date:
                        sell_price = self._load_price(pos['ts_code'], d)
                        if sell_price is not None:
                            break
                if sell_price is None:
                    sell_price = pos['buy_price']  # 估算：以买入价退出

            revenue = pos['shares'] * float(sell_price)
            comm_sell = max(revenue * COMMISSION, MIN_COMMISSION)
            tax = revenue * STAMP_TAX
            pnl = revenue - (pos['shares'] * pos['buy_price']) - pos['commission_buy'] - comm_sell - tax
            total_pnl += pnl

            ret_pct = pnl / (pos['shares'] * pos['buy_price']) * 100

            trades.append({
                'ts_code': pos['ts_code'],
                'industry': pos['industry'],
                'buy_date': buy_date,
                'sell_date': sell_date,
                'buy_price': round(pos['buy_price'], 2),
                'sell_price': round(float(sell_price), 2),
                'shares': pos['shares'],
                'pnl': round(pnl, 2),
                'return_pct': round(ret_pct, 2),
                'pe': float(pos['pe']),
                'pb': float(pos['pb']),
                'value_score': float(pos['value_score']),
                'hold_days': 365,  # 年度换仓，近似
            })

        ret_pct = total_pnl / total_buy_cost * 100
        wins = sum(1 for t in trades if t['pnl'] > 0)
        win_rate = wins / len(trades) * 100 if trades else 0

        return {
            'year': int(year_label),
            'trades': len(trades),
            'candidates': len(candidates),
            'selected': n_selected,
            'win_rate': round(win_rate, 1),
            'total_pnl': round(total_pnl),
            'return_pct': round(ret_pct, 2),
            'trades_detail': trades,
            'status': '正常',
        }

    def run_full(self):
        """运行全量回测（compound模式）"""
        print(f'\nClassic Value Engine — Phase 1')
        print(f'  持有{self.n_hold}只 | 年度换仓(5月) | {self.start_year}-{self.end_year}')
        print(f'  排除: {",".join(EXCLUDE_PREFIXES)}+ST+次新+PE<={PE_MIN}')
        print(f'  筛选: PE<行业中位数 + PB<{PB_MAX} + circ_mv>{CIRC_MV_MIN}万')
        print(f'  初始资金: {INITIAL_CAPITAL:,}元\n')

        capital = INITIAL_CAPITAL
        peak = INITIAL_CAPITAL
        meltdown = False
        yearly_results = []
        all_trades = []
        meltdown_year = None

        for idx in range(len(self.rebalance_dates) - 1):
            if meltdown:
                # 熔断年：记录跳过，但次年peak已重置，允许恢复交易
                buy_date = self.rebalance_dates[idx]
                year_label = buy_date[:4]
                yearly_results.append({
                    'year': int(year_label),
                    'trades': 0, 'candidates': 0, 'selected': 0,
                    'win_rate': 0,
                    'total_pnl': 0, 'return_pct': 0.0,
                    'capital': round(capital),
                    'status': '熔断',
                })
                meltdown = False  # 重置熔断，次年恢复（peak已在触发时重置）
                continue

            result = self._run_year(idx)
            if result is None or result['trades'] == 0:
                buy_date = self.rebalance_dates[idx]
                year_label = buy_date[:4]
                status = result['status'] if result and 'status' in result else '无数据'
                yearly_results.append({
                    'year': int(year_label),
                    'trades': 0, 'candidates': result.get('candidates', 0) if result else 0,
                    'selected': 0, 'win_rate': 0,
                    'total_pnl': 0, 'return_pct': 0.0,
                    'capital': round(capital),
                    'status': status,
                })
                continue

            capital += result['total_pnl']
            peak = max(peak, capital)
            dd = (capital - peak) / peak
            result['peak'] = round(peak)
            result['capital'] = round(capital)
            result['dd_from_peak'] = round(dd * 100, 2)

            # 熔断检查：触发后重置peak为当前权益，下次年度可恢复交易
            if not self.disable_meltdown and dd <= CAPITAL_DRAWDOWN_LIMIT:
                meltdown = True
                meltdown_year = result['year']
                result['status'] = '熔断触发'
                # 重置峰值为清算后权益，避免永久锁死（韵衡R3发现）
                peak = capital

            for t in result.get('trades_detail', []):
                all_trades.append(t)

            # 移除明细（太大，分别保存）
            result.pop('trades_detail', None)
            yearly_results.append(result)

            status = '赢' if result['total_pnl'] > 0 else '亏'
            print(f'  {result["year"]}: {result["trades"]}笔/{result["selected"]}只 '
                  f'胜率{result["win_rate"]:.0f}% '
                  f'PnL{result["total_pnl"]:+d} '
                  f'({result["return_pct"]:+.2f}%) '
                  f'权益{capital:.0f} '
                  f'回撤{dd*100:.1f}% '
                  f'[{status}] '
                  f'候选{result["candidates"]}')

        # 汇总
        n_years = len(yearly_results)
        total_pnl = capital - INITIAL_CAPITAL
        final_equity = capital
        ratio = final_equity / INITIAL_CAPITAL
        if ratio > 0 and n_years > 0:
            cagr = (pow(ratio, 1 / n_years) - 1) * 100
        else:
            cagr = -100.0

        active_years = sum(1 for r in yearly_results if r['trades'] > 0)
        meltdown_years = sum(1 for r in yearly_results if r.get('status') == '熔断'
                             or r.get('status') == '熔断触发')
        win_years = sum(1 for r in yearly_results if r['total_pnl'] > 0)
        avg_wr = sum(r['win_rate'] for r in yearly_results if r.get('trades', 0) > 0) / max(1, active_years)

        # 输出
        print(f'\n{"="*65}')
        print(f'  线路A 经典价值投资 Phase 1 — {self.start_year}-{self.end_year}')
        print(f'{"="*65}')
        print(f'  总PnL: {total_pnl:+d}元')
        print(f'  终值: {final_equity:.0f}元')
        print(f'  CAGR: {cagr:+.2f}%')
        if meltdown_years > 0:
            print(f'  活跃年: {active_years}/{n_years} (其中熔断{meltdown_years}年)')
        else:
            print(f'  活跃年: {active_years}/{n_years}')
        print(f'  盈利年: {win_years}/{n_years}')
        print(f'  年均胜率: {avg_wr:.1f}%')
        print(f'  总交易: 卖出{len(all_trades)}笔')
        if meltdown:
            print(f'  熔断触发: {meltdown_year}年 (峰值{peak}->终值{final_equity:.0f})')
        print(f'  最大回撤: 见年度明细')
        print()

        # 年度明细表
        print(f'  {"年份":>5} {"交易":>4} {"候选":>5} {"选入":>3} {"总盈亏":>8} {"收益率":>7} {"权益":>7} {"峰值回撤":>7}  {"状态"}')
        print(f'  {"-"*65}')
        for r in yearly_results:
            dd_str = f'{r["dd_from_peak"]:.1f}%' if 'dd_from_peak' in r else '-'
            cap = r.get('capital', 0)
            status = r.get('status', '')
            cand = r.get('candidates', 0)
            sel = r.get('selected', 0)
            wr = r.get('win_rate', 0)
            trades = r['trades']
            # 空仓行
            if trades == 0 and '空仓' in status:
                print(f'  {r["year"]:>5} {"-":>4} {cand:>5} {"-":>3} {"-":>8} {"-":>6}  {cap:>7.0f}  {dd_str:>7}  {status}')
            elif trades == 0 and '熔断' in status:
                print(f'  {r["year"]:>5} {"-":>4} {"-":>5} {"-":>3} {"-":>8} {"-":>6}  {cap:>7.0f}  {dd_str:>7}  {status}')
            else:
                print(f'  {r["year"]:>5} {trades:>4} {cand:>5} {sel:>3} '
                      f'{r["total_pnl"]:+>7d} '
                      f'{r["return_pct"]:+>6.2f}%'
                      f'{cap:>7.0f}'
                      f'{dd_str:>7}  {status}')

        # 保存结果
        output = {
            'mode': 'classic_value_phase1',
            'n_hold': self.n_hold,
            'start_year': self.start_year,
            'end_year': self.end_year,
            'years': n_years,
            'active_years': active_years,
            'total_pnl': total_pnl,
            'final_equity': round(final_equity),
            'cagr': round(cagr, 2),
            'win_years': win_years,
            'avg_win_rate': round(avg_wr, 1),
            'total_trades': len(all_trades),
            'meltdown_year': meltdown_year if meltdown else None,
            'meltdown_years': meltdown_years,
            'yearly': yearly_results,
            'trades': all_trades,
        }

        meltdown_suffix = '_nomeltdown' if self.disable_meltdown else ''
        out_path = f'classic_value_result_n{self.n_hold}{meltdown_suffix}.json'
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f'\n  已保存至 {out_path}')

        return output


# ============================================================
# 主入口
# ============================================================

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='线路A 经典价值投资 Phase 1')
    parser.add_argument('--n_hold', type=int, default=N_HOLD_DEFAULT,
                        help=f'持有只数 (默认{N_HOLD_DEFAULT})')
    parser.add_argument('--start', type=int, default=2012, help='起始年份')
    parser.add_argument('--end', type=int, default=2025, help='结束年份')
    parser.add_argument('--single_year', type=int, default=None,
                        help='单年验证（指定年份）')
    args = parser.parse_args()

    n_hold = args.n_hold

    engine = ClassicValueEngine(start_year=args.start, end_year=args.end, n_hold=n_hold)

    if args.single_year:
        result = engine.run_single_year(args.single_year)
        if result:
            print(f'\n{args.single_year}年单年验证结果:')
            print(f'  候选: {result.get("candidates", 0)}只')
            print(f'  选入: {result.get("selected", 0)}只')
            print(f'  交易: {result["trades"]}笔')
            print(f'  损益: {result["total_pnl"]:+d}')
            print(f'  收益率: {result["return_pct"]:+.2f}%')
            for t in result.get('trades_detail', []):
                print(f'    {t["ts_code"]}: {t["buy_price"]}->{t["sell_price"]} '
                      f'PnL{t["pnl"]:+} ({t["return_pct"]:+.1f}%)')
        else:
            print(f'{args.single_year}年无可选候选')
    else:
        output = engine.run_full()
