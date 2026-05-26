#!/usr/bin/env python3
"""
Promise 个股短线回测引擎 v2.0 · 穿行测试版
=============================================
12项铁律 + Cycle 002全部裁决落地

设计原则:
  - 任意交易日T只能用T日及之前的数据（不能偷看未来）
  - 池子每天动态变化（新股/ST/退市）
  - 前半段训练(2010-2017)，后半段测试(2018-2026)
  - 不行就是不行，不过拟合

用法:
  python3 -u 回测引擎_个股短线_v2.0.py --start 2010 --end 2026 --group A
  python3 -u 回测引擎_个股短线_v2.0.py --all    # 全部组合
"""
import os, sys, time, math, argparse
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional
import pandas as pd
import numpy as np

# ============================================================
# 配置
# ============================================================
DB_DIR = "E:/PromiseDB/tushare"
INITIAL_CAPITAL = 4_000
LOT_UNIT = 100
FEE_BUY = 0.0003      # 买入佣金
FEE_SELL = 0.0003 + 0.0005  # 卖出佣金+印花税
SLIPPAGE = 0.001      # 滑点

# --- 三组参数 ---
PARAM_GROUPS = {
    "A_激进": {
        "label": "A组(激进)",
        "max_positions": 1, "single_max_pct": 0.10,
        "stop_loss": -0.06, "tp1": 0.08, "tp2": 0.15,
        "max_hold": 15, "logic_ma": 10,
        "bounce_stop": -0.05, "bounce_max_hold": 3,
    },
    "B_保守": {
        "label": "B组(保守)",
        "max_positions": 2, "single_max_pct": 0.05,
        "stop_loss": -0.08, "tp1": 0.05, "tp2": 0.10,
        "max_hold": 10, "logic_ma": 20,
        "bounce_stop": -0.08, "bounce_max_hold": 3,
    },
    "C_折中": {
        "label": "C组(折中)",
        "max_positions": 1, "single_max_pct": 0.07,
        "stop_loss": -0.06, "tp1": 0.05, "tp2": 0.10,
        "max_hold": 12, "logic_ma": 20,
        "bounce_stop": -0.06, "bounce_max_hold": 3,
    },
}

# 累计涨幅阈值（三档对比）
PCT_THRESHOLDS = [0.01, 0.015, 0.02]

# 反弹阈值
BOUNCE_DROP_3D = -0.05
BOUNCE_DROP_5D = -0.08

# 六层筛选阈值
FILTER = {
    "min_amount": 50_000_000,      # 日均成交>=5000万
    "cap_low": 2_000_000_000,      # 流通市值>=20亿
    "cap_high": 200_000_000_000,   # 流通市值<=2000亿（放宽）
    "min_hv20": 0.20,              # 波动率>20%
    "max_price": 200,              # 股价<=200
    "min_list_days": 250,          # 上市>=250日
    "mf_consecutive_days": 3,      # 主力连续3日净流入
}


@dataclass
class Position:
    code: str; shares: int; avg_cost: float
    buy_date: str; mode: str        # "trend" / "bounce"
    hold_days: int = 0


class DailyData:
    """单日全市场数据缓存"""
    def __init__(self, df: pd.DataFrame):
        self.prices = dict(zip(df['ts_code'], df['close']))
        self.vols = dict(zip(df['ts_code'], df['volume']))
        self.amounts = dict(zip(df['ts_code'], df['amount']))
        self.turns = dict(zip(df['ts_code'], df.get('turnover_rate', [0]*len(df))))
        self.pct_chg = dict(zip(df['ts_code'], df['pct_chg']))
        self.circ_mv = dict(zip(df['ts_code'], df.get('circ_mv', [0]*len(df))))

        # MA计算: 每个code的收盘序列
        self._df = df


class WalkForwardEngine:
    def __init__(self, param_group: str, pct_threshold: float, bounce_stop_mode: str):
        self.p = PARAM_GROUPS[param_group]
        self.pct_threshold = pct_threshold
        self.bounce_stop_mode = bounce_stop_mode  # "tight"=韵衡-5% / "unified"=跟追涨
        if bounce_stop_mode == "unified":
            self.p['bounce_stop'] = self.p['stop_loss']
        self.cash = INITIAL_CAPITAL
        self.positions: List[Position] = []
        self.trades: List[dict] = []
        self.daily_value: List[dict] = []
        self.peak = INITIAL_CAPITAL

    def load_window(self, date: str, lookback: int = 120):
        """加载指定日期及之前的数据窗口（不偷看未来）"""
        year = int(date[:4])
        dfs = []
        date_int = int(date.replace('-', ''))
        for yr in range(year - 1, year + 1):
            f = f"{DB_DIR}/daily/daily_{yr}.parquet"
            if os.path.exists(f):
                df = pd.read_parquet(f)
                df['trade_date'] = pd.to_numeric(df['trade_date'], errors='coerce')
                df = df[df['trade_date'] <= date_int]
                dfs.append(df)
        if not dfs:
            return None
        return pd.concat(dfs, ignore_index=True)

    def calc_indicators(self, df: pd.DataFrame, code: str):
        """计算单只股票的指标（只用df中的数据，不偷看未来）"""
        g = df[df['ts_code'] == code].sort_values('trade_date')
        if len(g) < 60:
            return None
        closes = g['close'].values
        volumes = g['vol'].values
        amounts = g['amount'].values

        # MA
        ma20 = float(np.mean(closes[-20:])) if len(closes) >= 20 else closes[-1]
        ma60 = float(np.mean(closes[-60:])) if len(closes) >= 60 else closes[-1]

        # HV20
        returns = np.diff(np.log(closes[-21:]))
        hv20 = float(np.std(returns) * math.sqrt(252)) if len(returns) > 1 else 0.25

        # 量比
        vol5 = float(np.mean(volumes[-5:])) if len(volumes) >= 5 else volumes[-1]
        vol20 = float(np.mean(volumes[-20:])) if len(volumes) >= 20 else volumes[-1]
        vol_ratio = vol5 / vol20 if vol20 > 0 else 1

        # 近3日/5日跌幅
        drop_3d = (closes[-1] / closes[-4] - 1) if len(closes) >= 4 else 0
        drop_5d = (closes[-1] / closes[-6] - 1) if len(closes) >= 6 else 0

        # 累计涨幅（近3日）
        cum_chg_3d = (closes[-1] / closes[-4] - 1) if len(closes) >= 4 else 0

        # 主力资金连续净流入（需要moneyflow数据）
        mf_ok = False
        mf_consecutive = 0
        mf_pct = 0.0
        # mf_f = f"{DB_DIR}/moneyflow/mf_{str(g['trade_date'].iloc[-1])[:4]}.parquet"
        # 简化：用amount变化率代理（moneyflow文件单独加载太慢，先用daily的amount替代）
        # TODO: 接入moneyflow后替换为真实主力数据
        mf_ok = vol_ratio > 1.5 and cum_chg_3d > 0  # 放量+价涨 = 代理主力信号
        mf_pct = abs(cum_chg_3d)

        # 换手率自己算: vol*close/circ_mv
        cmv = g['circ_mv'].replace(0, np.nan)
        tv = (g['vol'] * g['close'] / cmv).replace([np.inf, -np.inf], np.nan).dropna()
        turn = float(np.mean(tv.iloc[-20:])) if len(tv) >= 20 else 3.0
        circ_mv_val = float(g['circ_mv'].dropna().iloc[-1]) if 'circ_mv' in g.columns and not g['circ_mv'].dropna().empty else 5e9

        return {
            'ma20': ma20, 'ma60': ma60, 'hv20': hv20,
            'vol_ratio': vol_ratio, 'drop_3d': drop_3d, 'drop_5d': drop_5d,
            'cum_chg_3d': cum_chg_3d, 'mf_ok': mf_ok, 'mf_pct': mf_pct,
            'price': closes[-1], 'amount_avg20': float(np.mean(amounts[-20:])),
            'turn': turn, 'circ_mv': circ_mv_val,
        }

    def screen_candidates(self, date: str):
        """六层筛选，返回候选列表"""
        df = self.load_window(date)
        if df is None or len(df) < 100:
            return []

        # === 预筛选层 (O(1), 不依赖历史窗口) ===
        df = df[df['amount'] >= 50000000]
        df = df[df['close'] <= 200]
        df = df[(df['circ_mv'].isna()) | (df['circ_mv'] >= 2e9)]

        codes = df['ts_code'].unique()
        candidates = []

        for code in codes:
            indic = self.calc_indicators(df, code)
            if indic is None:
                continue

            # L1: 安全（简化，TODO:接入ST数据）
            # L2: 流动性
            if indic['amount_avg20'] < FILTER['min_amount']:
                continue
            if indic['circ_mv'] < FILTER['cap_low'] or indic['circ_mv'] > FILTER['cap_high']:
                continue
            # L3: 波动率
            if indic['hv20'] < FILTER['min_hv20']:
                continue
            # L5: 价格
            if indic['price'] > FILTER['max_price']:
                continue

            # 追涨信号
            trend_signal = (
                indic['mf_ok'] and
                indic['cum_chg_3d'] >= self.pct_threshold and
                indic['price'] > indic['ma20']
            )
            # 反弹信号
            bounce_signal = (
                indic['drop_3d'] <= BOUNCE_DROP_3D or
                indic['drop_5d'] <= BOUNCE_DROP_5D
            )

            if trend_signal or bounce_signal:
                # 综合评分
                score = (
                    indic['mf_pct'] * 0.4 +
                    indic['vol_ratio'] * 0.3 +
                    (indic['price'] / indic['ma20'] - 1) * 0.3
                )
                candidates.append({
                    'code': code, 'price': indic['price'],
                    'score': score, 'mode': 'trend' if trend_signal else 'bounce',
                    'indic': indic,
                })

        # 按评分排序，取TOP5
        candidates.sort(key=lambda x: x['score'], reverse=True)
        return candidates[:5]

    def run(self, start_year: int = 2010, end_year: int = 2026) -> dict:
        """执行穿行回测"""
        t0 = time.time()
        trades_total = 0

        for year in range(start_year, end_year + 1):
            f = f"{DB_DIR}/daily/daily_{year}.parquet"
            if not os.path.exists(f):
                continue
            yr_t0 = time.time()
            df = pd.read_parquet(f)
            dates = sorted(df['trade_date'].unique())
            yr_trades = 0
            yr_candidates = 0

            for i, trade_date in enumerate(dates):
                d_str = f"{str(trade_date)[:4]}-{str(trade_date)[4:6]}-{str(trade_date)[6:8]}"

                # 每日筛选候选池
                candidates = self.screen_candidates(d_str) if i % 1 == 0 else []
                if candidates:
                    yr_candidates += len(candidates)

                # 检查现有持仓
                for pos in list(self.positions):
                    pos.hold_days += 1
                    row = df[(df['ts_code'] == pos.code) & (df['trade_date'] == trade_date)]
                    if row.empty:
                        continue
                    price = float(row['close'].iloc[0])
                    chg = (price - pos.avg_cost) / pos.avg_cost
                    exit_reason = None

                    if pos.mode == 'bounce':
                        sl = self.p['bounce_stop']
                        mh = self.p['bounce_max_hold']
                    else:
                        sl = self.p['stop_loss']
                        mh = self.p['max_hold']

                    if chg <= sl:
                        exit_reason = f'止损{chg:.1%}'
                    elif chg >= self.p['tp2']:
                        exit_reason = f'止盈2级{chg:.1%}'
                    elif chg >= self.p['tp1']:
                        exit_reason = f'止盈1级{chg:.1%}'
                    elif pos.hold_days >= mh:
                        exit_reason = f'到期{pos.hold_days}天'

                    if exit_reason:
                        self._sell(pos, price, exit_reason, d_str, trade_date)
                        trades_total += 1
                        yr_trades += 1

                # 开新仓
                for c in candidates:
                    if len(self.positions) >= self.p['max_positions']:
                        break
                    if self.cash < c['price'] * LOT_UNIT * 1.01:
                        break
                    pos = Position(
                        code=c['code'], shares=LOT_UNIT,
                        avg_cost=c['price'], buy_date=d_str, mode=c['mode']
                    )
                    cost = c['price'] * LOT_UNIT * (1 + FEE_BUY + SLIPPAGE)
                    self.cash -= cost
                    self.positions.append(pos)
                    self.trades.append({
                        'date': d_str, 'action': 'BUY', 'code': c['code'],
                        'price': c['price'], 'shares': LOT_UNIT, 'mode': c['mode'],
                        'cost': round(cost, 2), 'cash': round(self.cash, 2),
                    })

                # 日终权益
                pos_val = sum(
                    p.shares * float(df[(df['ts_code']==p.code)&(df['trade_date']==trade_date)]['close'].iloc[0])
                    if not df[(df['ts_code']==p.code)&(df['trade_date']==trade_date)].empty
                    else p.avg_cost * p.shares
                    for p in self.positions
                )
                total = self.cash + pos_val
                self.peak = max(self.peak, total)
                self.daily_value.append({'date': d_str, 'equity': round(total, 2)})

            # 年报
            yr_elapsed = time.time() - yr_t0
            yr_pos_val = sum(
                p.shares * float(df[(df['ts_code']==p.code)&(df['trade_date']==dates[-1])]['close'].iloc[0])
                if not df[(df['ts_code']==p.code)&(df['trade_date']==dates[-1])].empty
                else p.avg_cost * p.shares for p in self.positions
            )
            yr_equity = self.cash + yr_pos_val
            yr_ret = (yr_equity - INITIAL_CAPITAL) / INITIAL_CAPITAL * 100
            print(f'  {year}: 权益={yr_equity:.0f} 累计{yr_ret:+.1f}% 候选均{yr_candidates/max(1,len(dates)):.0f}只/日 交易{yr_trades}笔 {yr_elapsed:.0f}s')

        # 清仓
        final = self.cash
        for p in self.positions:
            final += p.shares * p.avg_cost
        ret = (final - INITIAL_CAPITAL) / INITIAL_CAPITAL
        years = max(1, (end_year - start_year + 1))
        cagr = (final / INITIAL_CAPITAL) ** (1 / years) - 1
        sells = [t for t in self.trades if t['action'] == 'SELL']
        wins = [s for s in sells if s.get('pnl', 0) > 0]
        dd = 0.0
        pk = INITIAL_CAPITAL
        for v in self.daily_value:
            pk = max(pk, v['equity'])
            d = (v['equity'] - pk) / pk if pk > 0 else 0
            dd = min(dd, d)

        return {
            'group': self.p['label'],
            'pct_threshold': self.pct_threshold,
            'bounce_stop_mode': self.bounce_stop_mode,
            'final_equity': round(final, 2),
            'return_pct': round(ret * 100, 2),
            'cagr_pct': round(cagr * 100, 2),
            'max_dd_pct': round(dd * 100, 2),
            'trades': len(sells),
            'win_rate': round(len(wins)/len(sells)*100, 1) if sells else 0,
            'total_pnl': round(sum(s.get('pnl', 0) for s in sells), 2),
            'elapsed_min': round((time.time()-t0)/60, 1),
        }

    def _sell(self, pos, price, reason, d_str, trade_date):
        revenue = price * pos.shares * (1 - FEE_SELL - SLIPPAGE)
        pnl = revenue - pos.avg_cost * pos.shares * (1 + FEE_BUY + SLIPPAGE)
        self.cash += revenue
        self.trades.append({
            'date': d_str, 'action': 'SELL', 'code': pos.code,
            'price': price, 'shares': pos.shares, 'reason': reason,
            'pnl': round(pnl, 2), 'hold_days': pos.hold_days, 'mode': pos.mode,
            'cash': round(self.cash, 2),
        })
        self.positions.remove(pos)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=int, default=2010)
    parser.add_argument("--end", type=int, default=2016)
    parser.add_argument("--group", type=str, default="C_折中")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--pct", type=float, default=0.015)
    parser.add_argument("--bounce", type=str, default="tight",
                       choices=["tight", "unified"])
    args = parser.parse_args()

    groups = list(PARAM_GROUPS.keys()) if args.all else [args.group]
    pcts = PCT_THRESHOLDS if args.all else [args.pct]
    bounces = ["tight", "unified"] if args.all else [args.bounce]

    results = []
    for g in groups:
        for pct in pcts:
            for bm in bounces:
                engine = WalkForwardEngine(g, pct, bm)
                r = engine.run(args.start, args.end)
                results.append(r)
                print(f"{r['group']} pct={pct} bounce={bm}: "
                      f"ret={r['return_pct']:+.2f}% dd={r['max_dd_pct']:.2f}% "
                      f"trades={r['trades']} wr={r['win_rate']}%")

    if len(results) > 1:
        best = max(results, key=lambda x: x['return_pct'])
        print(f"\n最佳: {best['group']} pct={best['pct_threshold']} bounce={best['bounce_stop_mode']} "
              f"收益={best['return_pct']:+.2f}%")


if __name__ == "__main__":
    main()
