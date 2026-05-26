#!/usr/bin/env python3
"""
Promise 个股短线回测 v3.0 — Cycle 004裁决落地
=============================================
新增:
  1. 市场闸门: 追涨仅牛/震强, 反弹全象限
  2. ATR动态止损 (ATR(14)×1.0)
  3. 反弹右侧确认: 跌>=5%+收阳+量比>1.0
  4. 连续跌停竞价清仓
  5. 起飞前检查+年报进度

用法: python3 -u 回测引擎_v3.0.py --year 2015
"""
import os, sys, time, math, argparse
from dataclasses import dataclass
from typing import List
import pandas as pd
import numpy as np

DB = "E:/PromiseDB/tushare/daily"
INIT_CASH = 4000; LOT = 100
FEE = 0.0011; SLIP = 0.001


@dataclass
class Pos:
    code: str; shares: int; cost: float; date: str; mode: str
    days: int = 0; limit_dn: int = 0  # 连续跌停计数


class Engine:
    def __init__(self, quadrant="震强"):
        self.quadrant = quadrant  # 牛市/震强=追涨+反弹, 震弱/熊=仅反弹
        self.cash = INIT_CASH
        self.holds: List[Pos] = []
        self.trades: List[dict] = []
        self.eq: List[dict] = []

    def load_year(self, yr):
        f = f"{DB}/daily_{yr}.parquet"
        if not os.path.exists(f): return None, None
        df = pd.read_parquet(f)
        df['td'] = pd.to_numeric(df['trade_date'], errors='coerce')

        # 预筛
        df['ok'] = True
        df.loc[df['amount'] < 50000, 'ok'] = False
        df.loc[df['close'] > 200, 'ok'] = False

        # 批量指标
        for col in ['ma20','hv20','vr','drop3','drop5','atr14']:
            df[col] = np.nan

        for code, grp in df[df['ok']].groupby('ts_code'):
            grp = grp.sort_values('td')
            idx = grp.index
            if len(grp) < 60:
                df.loc[idx, 'ok'] = False
                continue
            c = grp['close'].values
            h = grp['high'].values
            lo = grp['low'].values
            v = grp['vol'].values

            df.loc[idx, 'ma20'] = pd.Series(c).rolling(20).mean().values
            rets = pd.Series(c).pct_change()
            df.loc[idx, 'hv20'] = (rets.rolling(20).std() * math.sqrt(252)).values
            df.loc[idx, 'vr'] = (pd.Series(v).rolling(5).mean() /
                                  pd.Series(v).rolling(20).mean()).values
            df.loc[idx, 'drop3'] = (pd.Series(c)/pd.Series(c).shift(3)-1).values
            df.loc[idx, 'drop5'] = (pd.Series(c)/pd.Series(c).shift(5)-1).values
            # ATR(14)
            tr = np.maximum(h-lo, np.maximum(abs(h-pd.Series(c).shift(1)),
                       abs(lo-pd.Series(c).shift(1))))
            df.loc[idx, 'atr14'] = pd.Series(tr).rolling(14).mean().values

        return df, sorted(df['td'].unique())

    def candidates(self, df, date):
        day = df[df['td'] == date]
        if day.empty: return []
        m = day['ok'] & (day['hv20'] >= 0.20) & (day['amount'] >= 50000) & (day['close'] <= 200)
        cand = day[m].copy()
        if cand.empty: return []

        # 追涨 (仅牛/震强)
        trend = []
        if self.quadrant in ("牛市", "震强"):
            t = cand[(cand['ma20'].notna()) & (cand['close'] > cand['ma20']) & (cand['pct_chg'] > 0)]
            for _, r in t.iterrows():
                trend.append({'code': r['ts_code'], 'price': r['close'],
                    'atr': r['atr14'] if pd.notna(r['atr14']) else r['close']*0.03,
                    'score': abs(r['pct_chg'])*0.5+(r['close']/r['ma20']-1)*0.5, 'mode': 'trend'})

        # 反弹 (全象限, 右侧确认: drop>=5%+收阳+量比>1.0)
        bounce = []
        b = cand[(cand['drop3'].notna()) & (cand['drop3'] <= -0.05) &
                 (cand['close'] > cand['open']) & (cand['vr'] > 1.0)]
        for _, r in b.iterrows():
            bounce.append({'code': r['ts_code'], 'price': r['close'],
                'atr': r['atr14'] if pd.notna(r['atr14']) else r['close']*0.03,
                'score': abs(r['drop3'])*0.6+r['vr']*0.4, 'mode': 'bounce'})

        result = trend + bounce
        result.sort(key=lambda x: x['score'], reverse=True)
        return result[:3]

    def run(self, start=2010, end=2015):
        t0 = time.time()
        for yr in range(start, end+1):
            yr_t0 = time.time()
            df, dates = self.load_year(yr)
            if df is None: continue
            yr_trades = 0
            yr_cand = 0
            for date in dates:
                day = df[df['td'] == date]
                prices = dict(zip(day['ts_code'], day['close']))
                pct_chg = dict(zip(day['ts_code'], day['pct_chg']))

                # 检查持仓
                for pos in list(self.holds):
                    pos.days += 1
                    if pos.code not in prices:
                        continue
                    price = prices[pos.code]
                    chg = (price - pos.cost) / pos.cost

                    # 跌停检测
                    if pct_chg.get(pos.code, 0) <= -9.5:
                        pos.limit_dn += 1
                    else:
                        pos.limit_dn = 0

                    exit_reason = None
                    # 连续跌停→竞价清仓
                    if pos.limit_dn >= 2:
                        exit_reason = '连续跌停清仓'
                    # ATR止损
                    row = day[day['ts_code'] == pos.code]
                    if not row.empty:
                        atr = row['atr14'].iloc[0]
                        if pd.notna(atr) and chg <= -atr / pos.cost:
                            exit_reason = f'ATR止损{chg:.1%}'
                    # 止盈
                    if chg >= 0.08:
                        exit_reason = f'止盈{chg:.1%}'
                    elif chg >= 0.05:
                        exit_reason = f'止盈一级{chg:.1%}'
                    # 到期
                    mh = 3 if pos.mode == 'bounce' else 15
                    if pos.days >= mh:
                        exit_reason = f'到期{pos.days}d'

                    if exit_reason:
                        rev = price * pos.shares * (1 - FEE - SLIP)
                        pnl = rev - pos.cost * pos.shares * (1 + FEE + SLIP)
                        self.cash += rev
                        self.trades.append({'yr': yr, 'date': str(date), 'act': 'SELL',
                            'code': pos.code, 'pnl': round(pnl,2), 'reason': exit_reason})
                        self.holds.remove(pos)
                        yr_trades += 1

                # 开仓
                cands = self.candidates(df, date)
                if cands: yr_cand += len(cands)
                for c in cands:
                    if len(self.holds) >= 1: break
                    if self.cash < c['price'] * LOT * 1.01: break
                    cost = c['price'] * LOT * (1 + FEE + SLIP)
                    self.cash -= cost
                    self.holds.append(Pos(c['code'], LOT, c['price'], str(date), c['mode']))
                    self.trades.append({'yr': yr, 'date': str(date), 'act': 'BUY',
                        'code': c['code'], 'price': c['price'], 'mode': c['mode']})

                pv = sum(p.shares * prices.get(p.code, p.cost) for p in self.holds)
                self.eq.append({'date': str(date), 'eq': round(self.cash+pv, 2)})

            # 年报
            elast = time.time() - yr_t0
            pv = 0
            for p in self.holds:
                pd_row = df[(df['ts_code']==p.code) & (df['td']==dates[-1])]
                pv += p.shares * (pd_row['close'].iloc[0] if not pd_row.empty else p.cost)
            eq = self.cash + pv
            ret = (eq-INIT_CASH)/INIT_CASH*100
            print(f'  {yr}: 权益={eq:.0f} {ret:+.1f}% 候选均{yr_cand/max(1,len(dates)):.0f}/日 交易{yr_trades}笔 {elast:.0f}s')

        sells = [t for t in self.trades if t['act']=='SELL']
        wins = [s for s in sells if s['pnl']>0]
        final = self.cash
        for p in self.holds:
            final += p.shares * p.cost
        ret = (final-INIT_CASH)/INIT_CASH
        dd = 0; pk = INIT_CASH
        for v in self.eq:
            pk = max(pk, v['eq'])
            dd = min(dd, (v['eq']-pk)/pk)
        return {'ret': round(ret*100,2), 'dd': round(dd*100,2), 'trades': len(sells),
                'wr': round(len(wins)/len(sells)*100,1) if sells else 0,
                'pnl': round(sum(s['pnl'] for s in sells),2),
                'elapsed': round((time.time()-t0)/60,1)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=2015)
    parser.add_argument("--quadrant", type=str, default="震强")
    args = parser.parse_args()
    e = Engine(args.quadrant)
    r = e.run(args.year, args.year)
    print(f"\nret={r['ret']:+.2f}% dd={r['dd']:.2f}% trades={r['trades']} wr={r['wr']}% pnl={r['pnl']:+.2f} {r['elapsed']}min")


if __name__ == "__main__":
    main()
