#!/usr/bin/env python3
"""
Promise 个股短线回测引擎 v2.1 · 穿行测试版（内存优化）
=====================================================
v2.0架构问题: 每天load_window加载Parquet→太慢
v2.1修复: 年份数据一次性加载→指标批量计算→每天SQL式查询

用法:
  python3 -u 回测引擎_个股短线_v2.1.py --start 2010 --end 2015 --group C
"""
import os, sys, time, math, argparse
from dataclasses import dataclass
from typing import List, Dict
import pandas as pd
import numpy as np

DB_DIR = "E:/PromiseDB/tushare"
INITIAL_CAPITAL = 4_000; LOT_UNIT = 100
FEE_BUY = 0.0003; FEE_SELL = 0.0008; SLIPPAGE = 0.001

PARAM_GROUPS = {
    "A_激进": {"max_pos":1,"single_pct":0.10,"sl":-0.06,"tp1":0.08,"tp2":0.15,"mh":15,"b_sl":-0.05,"b_mh":3},
    "B_保守": {"max_pos":2,"single_pct":0.05,"sl":-0.08,"tp1":0.05,"tp2":0.10,"mh":10,"b_sl":-0.08,"b_mh":3},
    "C_折中": {"max_pos":1,"single_pct":0.07,"sl":-0.06,"tp1":0.05,"tp2":0.10,"mh":12,"b_sl":-0.06,"b_mh":3},
}

@dataclass
class Position:
    code: str; shares: int; cost: float; buy_date: str; mode: str; days: int = 0


class Engine:
    def __init__(self, g, pct, bounce):
        self.p = PARAM_GROUPS[g]
        self.pct = pct
        self.bounce = bounce  # "tight" or "unified"
        if bounce == "unified":
            self.p["b_sl"] = self.p["sl"]
        self.cash = INITIAL_CAPITAL
        self.positions: List[Position] = []
        self.trades: List[dict] = []
        self.daily_eq: List[dict] = []

    def load_year(self, year):
        """加载单年数据+预筛选+指标计算，返回DataFrame"""
        f = f"{DB_DIR}/daily/daily_{year}.parquet"
        if not os.path.exists(f):
            return None
        df = pd.read_parquet(f)
        df['trade_date'] = pd.to_numeric(df['trade_date'], errors='coerce')
        dates = sorted(df['trade_date'].unique())

        # 预筛选：过滤掉绝不可能进池子的股票（廉价条件）
        df['ok'] = True
        df.loc[df['amount'] < 50000, 'ok'] = False  # amount单位千元, 50000千元=5000万元
        df.loc[df['close'] > 200, 'ok'] = False

        # 初始化指标列
        for col in ['ma20','ma60','hv20','vol_ratio','drop_3d','drop_5d']:
            df[col] = np.nan

        # 计算关键指标（仅对预筛通过的股票）
        active = df[df['ok']].copy()
        for code, grp in active.groupby('ts_code'):
            grp = grp.sort_values('trade_date')
            if len(grp) < 60:
                df.loc[grp.index, 'ok'] = False
                continue
            c = grp['close'].values
            df.loc[grp.index, 'ma20'] = pd.Series(c).rolling(20).mean().values
            df.loc[grp.index, 'ma60'] = pd.Series(c).rolling(60).mean().values
            # HV20
            rets = pd.Series(c).pct_change()
            hv20 = rets.rolling(20).std() * math.sqrt(252)
            df.loc[grp.index, 'hv20'] = hv20.values
            # 量比
            v = grp['vol'].values
            df.loc[grp.index, 'vol_ratio'] = (pd.Series(v).rolling(5).mean() /
                                               pd.Series(v).rolling(20).mean()).values
            # N日跌幅
            df.loc[grp.index, 'drop_3d'] = (pd.Series(c) / pd.Series(c).shift(3) - 1).values
            df.loc[grp.index, 'drop_5d'] = (pd.Series(c) / pd.Series(c).shift(5) - 1).values

        # 换手率
        cmv = df['circ_mv'].replace(0, np.nan)
        df['turn_calc'] = (df['vol'] * df['close'] / cmv).replace([np.inf, -np.inf], np.nan)

        return df, dates

    def daily_candidates(self, df, date_int):
        """单日候选池筛选"""
        day = df[df['trade_date'] == date_int]
        if day.empty:
            return []

        # 六层筛选
        mask = day['ok'].copy()
        mask &= day['hv20'] >= 0.20
        mask &= day['turn_calc'] >= 1.5
        mask &= day['close'].between(1, 200)
        mask &= day['amount'] >= 50000  # 千元单位

        candidates = day[mask].copy()
        if candidates.empty:
            return []

        # 追涨信号
        trend = candidates[
            (candidates['close'] > candidates['ma20']) &
            (candidates['pct_chg'] > 0)
        ].copy()
        # 反弹信号
        bounce = candidates[
            (candidates['drop_3d'] <= -0.05) | (candidates['drop_5d'] <= -0.08)
        ].copy()

        # 评分排序
        result = []
        for _, r in trend.iterrows():
            score = abs(r['pct_chg'])*0.4 + r['vol_ratio']*0.3 + (r['close']/r['ma20']-1)*0.3
            result.append({'code': r['ts_code'], 'price': r['close'], 'score': score, 'mode': 'trend'})
        for _, r in bounce.iterrows():
            score = abs(r['drop_3d'])*0.5 + r['vol_ratio']*0.3 + (r['close']/r['ma20']-1)*0.2
            result.append({'code': r['ts_code'], 'price': r['close'], 'score': score, 'mode': 'bounce'})

        result.sort(key=lambda x: x['score'], reverse=True)
        return result[:5]

    def run(self, start=2010, end=2015):
        t0 = time.time()
        for year in range(start, end + 1):
            yr_t0 = time.time()
            loaded = self.load_year(year)
            if loaded is None:
                continue
            df, dates = loaded

            yr_trades = 0
            yr_cand = 0
            for date_int in dates:
                # 检查持仓
                day_data = df[df['trade_date'] == date_int]
                prices = dict(zip(day_data['ts_code'], day_data['close']))
                for pos in list(self.positions):
                    pos.days += 1
                    if pos.code not in prices:
                        continue
                    price = prices[pos.code]
                    chg = (price - pos.cost) / pos.cost
                    sl = self.p['b_sl'] if pos.mode == 'bounce' else self.p['sl']
                    mh = self.p['b_mh'] if pos.mode == 'bounce' else self.p['mh']
                    exit_reason = None
                    if chg <= sl:
                        exit_reason = f'止损'
                    elif chg >= self.p['tp2']:
                        exit_reason = f'止盈2'
                    elif chg >= self.p['tp1']:
                        exit_reason = f'止盈1'
                    elif pos.days >= mh:
                        exit_reason = f'到期'
                    if exit_reason:
                        rev = price * pos.shares * (1 - FEE_SELL - SLIPPAGE)
                        pnl = rev - pos.cost * pos.shares * (1 + FEE_BUY + SLIPPAGE)
                        self.cash += rev
                        self.trades.append({
                            'date': str(date_int), 'action': 'SELL', 'code': pos.code,
                            'pnl': round(pnl, 2), 'reason': exit_reason,
                        })
                        self.positions.remove(pos)
                        yr_trades += 1

                # 开新仓
                candidates = self.daily_candidates(df, date_int)
                if candidates:
                    yr_cand += len(candidates)
                for c in candidates:
                    if len(self.positions) >= self.p['max_pos']:
                        break
                    if self.cash < c['price'] * LOT_UNIT * 1.01:
                        break
                    cost = c['price'] * LOT_UNIT * (1 + FEE_BUY + SLIPPAGE)
                    self.cash -= cost
                    self.positions.append(Position(
                        code=c['code'], shares=LOT_UNIT, cost=c['price'],
                        buy_date=str(date_int), mode=c['mode']
                    ))

                # 日终权益
                pv = sum(p.shares * prices.get(p.code, p.cost) for p in self.positions)
                self.daily_eq.append({'date': str(date_int), 'eq': round(self.cash + pv, 2)})

            yr_elapsed = time.time() - yr_t0
            pv = sum(p.shares * float(df[df['trade_date']==dates[-1]]['close'].iloc[0])
                     if p.code in prices else p.cost * p.shares for p in self.positions)
            eq = self.cash + pv
            ret = (eq - INITIAL_CAPITAL) / INITIAL_CAPITAL * 100
            print(f'  {year}: 权益={eq:.0f} 累计{ret:+.1f}% 候选均{yr_cand/max(1,len(dates)):.0f}只/日 交易{yr_trades}笔 {yr_elapsed:.0f}s')

        # 最终统计
        sells = [t for t in self.trades if t['action'] == 'SELL']
        wins = [s for s in sells if s['pnl'] > 0]
        final = self.cash + sum(p.shares * p.cost for p in self.positions)
        ret = (final - INITIAL_CAPITAL) / INITIAL_CAPITAL
        dd = 0
        pk = INITIAL_CAPITAL
        for v in self.daily_eq:
            pk = max(pk, v['eq'])
            dd = min(dd, (v['eq']-pk)/pk)

        return {
            'return_pct': round(ret*100,2), 'dd_pct': round(dd*100,2),
            'trades': len(sells), 'win_rate': round(len(wins)/len(sells)*100,1) if sells else 0,
            'total_pnl': round(sum(s['pnl'] for s in sells),2),
            'elapsed': round((time.time()-t0)/60,1),
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=int, default=2010)
    parser.add_argument("--end", type=int, default=2015)
    parser.add_argument("--group", type=str, default="C_折中")
    parser.add_argument("--pct", type=float, default=0.015)
    parser.add_argument("--bounce", type=str, default="tight")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    groups = list(PARAM_GROUPS.keys()) if args.all else [args.group]
    results = []
    for g in groups:
        e = Engine(g, args.pct, args.bounce)
        r = e.run(args.start, args.end)
        r['group'] = g
        results.append(r)
        print(f"\n{g}: ret={r['return_pct']:+.2f}% dd={r['dd_pct']:.2f}% trades={r['trades']} wr={r['win_rate']}% pnl={r['total_pnl']:+.2f} {r['elapsed']}min")

    if len(results) > 1:
        best = max(results, key=lambda x: x['return_pct'])
        print(f"\n最佳: {best['group']}")


if __name__ == "__main__":
    main()
