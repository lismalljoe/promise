#!/usr/bin/env python3
"""
Promise 个股短线回测引擎 v1.1
==============================
六层筛选 + 双模式(强势追涨/超跌反弹) + A/B/C三组参数对比

用法:
  python3 -u 回测引擎_个股短线_v1.0.py --start 2006 --end 2026
  python3 -u 回测引擎_个股短线_v1.0.py --start 2024 --end 2024 --group A
"""
import argparse, os, sys, time, math
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional
import numpy as np
import pandas as pd

# ============================================================
DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                         "数据", "A股全市场日线", "a_share_daily_all.parquet")
INITIAL_CAPITAL = 4000
LOT_UNIT = 100
TRANSACTION_COST = 0.0003
STAMP_TAX_SELL = 0.0005
SLIPPAGE = 0.001

# 六层筛选
FILTER = {
    "min_turnover_amount": 50_000_000,
    "cap_low": 2_000_000_000, "cap_high": 20_000_000_000,
    "min_hv_20": 0.20, "min_turnover_rate": 0.01,  # ETF测试放宽
    "max_price": 200, "max_per_industry": 2,
}

# A/B/C三组参数
PARAM_GROUPS = {
    "A_激进_盈丰": {
        "max_positions": 1, "single_max_pct": 0.10,
        "stop_loss": -0.03, "take_profit_1": 0.08, "take_profit_2": 0.15,
        "max_hold_days": 5, "stop_loss_ma": 10,
        "label": "A组(盈丰-激进) -3%止损 集中1只 止盈8/15%",
    },
    "B_保守_韵衡": {
        "max_positions": 2, "single_max_pct": 0.05,
        "stop_loss": -0.08, "take_profit_1": 0.05, "take_profit_2": 0.10,
        "max_hold_days": 5, "stop_loss_ma": 10,
        "label": "B组(韵衡-保守) -8%止损 分散2只 止盈5/10%",
    },
    "C_折中": {
        "max_positions": 1, "single_max_pct": 0.07,
        "stop_loss": -0.05, "take_profit_1": 0.05, "take_profit_2": 0.10,
        "max_hold_days": 5, "stop_loss_ma": 10,
        "label": "C组(折中) -5%止损 集中1只 止盈5/10%",
    },
}


@dataclass
class Position:
    code: str; shares: int; avg_cost: float
    buy_date: str; mode: str; hold_days: int = 0


class StockScreener:
    def __init__(self, df: pd.DataFrame):
        self.df = df

    def get_candidates(self, date: str) -> List[dict]:
        d = pd.Timestamp(date)
        cutoff = d - pd.Timedelta(days=120)
        recent = self.df[(self.df['date'] >= cutoff) & (self.df['date'] <= d)]
        if len(recent) < 100:
            return []

        candidates = []
        for code, grp in recent.groupby('code'):
            grp = grp.sort_values('date')
            if len(grp) < 60:
                continue
            last20 = grp.iloc[-20:]

            avg_amount = last20['amount'].mean()
            if avg_amount < FILTER['min_turnover_amount']:
                continue

            returns = grp['close'].pct_change().dropna().iloc[-20:]
            if len(returns) < 10:
                continue
            hv20 = returns.std() * math.sqrt(252)
            if hv20 < FILTER['min_hv_20']:
                continue

            avg_turn = last20['turn'].mean()
            if avg_turn < FILTER['min_turnover_rate']:
                continue

            price = last20.iloc[-1]['close']
            if price > FILTER['max_price'] or price <= 0:
                continue

            closes = grp['close'].values
            ma20 = pd.Series(closes[-20:]).mean() if len(closes) >= 20 else price
            ma60 = pd.Series(closes[-60:]).mean() if len(closes) >= 60 else price
            vol5 = grp['volume'].iloc[-5:].mean()
            vol20 = last20['volume'].mean()
            vol_ratio = vol5 / vol20 if vol20 > 0 else 1
            drop_3d = (closes[-1] / closes[-4] - 1) if len(closes) >= 4 else 0

            candidates.append({
                'code': code, 'price': price, 'hv20': hv20,
                'ma20': ma20, 'ma60': ma60, 'vol_ratio': vol_ratio,
                'avg_amount': avg_amount, 'turn': avg_turn,
                'drop_3d': drop_3d,
                'bounce_vol_shrink': vol5 < vol20 * 0.7,
            })
        return candidates


class SwingBacktest:
    def __init__(self, params: dict):
        self.p = params
        self.cash = INITIAL_CAPITAL
        self.positions: List[Position] = []
        self.trade_log: List[dict] = []
        self.daily_equity: List[dict] = []
        self.peak_equity = INITIAL_CAPITAL

    def load_data(self) -> pd.DataFrame:
        if not os.path.exists(DATA_FILE):
            raise FileNotFoundError(f"数据不存在: {DATA_FILE}")
        df = pd.read_parquet(DATA_FILE)
        return df

    def trend_entry(self, c: dict) -> bool:
        return c['price'] > c['ma20'] > c['ma60'] and c['vol_ratio'] > 1.5

    def bounce_entry(self, c: dict) -> bool:
        return c['drop_3d'] < -0.10 and c['bounce_vol_shrink']

    def check_exits(self, bar, pos: Position) -> List[str]:
        price = float(bar['close']) if hasattr(bar, '__getitem__') else float(bar.close)
        chg = (price - pos.avg_cost) / pos.avg_cost
        exits = []

        if chg <= self.p['stop_loss']:
            exits.append('stop_loss')
        elif chg >= self.p['take_profit_2']:
            exits.append('take_profit_2')
        elif chg >= self.p['take_profit_1']:
            exits.append('take_profit_1')
        if price < float(bar.get('ma20', price)):
            exits.append('logic')
        if pos.hold_days >= self.p['max_hold_days']:
            exits.append('time')
        return exits

    def run_monthly(self, candidates: List[dict]):
        trend_picks = [c for c in candidates if self.trend_entry(c)]
        bounce_picks = [c for c in candidates if self.bounce_entry(c)]
        trend_picks.sort(key=lambda x: x['vol_ratio'], reverse=True)
        bounce_picks.sort(key=lambda x: x['drop_3d'])
        picks = trend_picks[:2] + bounce_picks[:2]

        for c in picks:
            if len(self.positions) >= self.p['max_positions']:
                break
            price = c['price']
            max_shares = int(self.cash * self.p['single_max_pct'] / price / LOT_UNIT) * LOT_UNIT
            if max_shares < LOT_UNIT:
                continue
            cost = price * max_shares * (1 + TRANSACTION_COST + SLIPPAGE)
            if cost > self.cash * 0.5:
                max_shares = int(self.cash * 0.5 / price / LOT_UNIT) * LOT_UNIT
                if max_shares < LOT_UNIT:
                    continue
                cost = price * max_shares * (1 + TRANSACTION_COST + SLIPPAGE)

            mode = 'trend' if c in trend_picks else 'bounce'
            pos = Position(code=c['code'], shares=max_shares, avg_cost=price,
                          buy_date='', mode=mode)
            self.positions.append(pos)
            self.cash -= cost
            self.trade_log.append({
                'date': '', 'action': 'BUY', 'code': c['code'],
                'price': price, 'shares': max_shares, 'mode': mode,
                'cost': round(cost, 2), 'cash': round(self.cash, 2),
            })

    def daily_check(self, date: str, prices: dict, bars: dict):
        for pos in list(self.positions):
            if pos.code not in prices:
                continue
            pos.hold_days += 1
            bar = bars.get(pos.code)
            if bar is None:
                continue
            exits = self.check_exits(bar, pos)
            if exits:
                self.sell_position(pos, bar, exits[0], date)

    def sell_position(self, pos: Position, bar, reason: str, date: str):
        price = float(bar['close']) if hasattr(bar, '__getitem__') else float(bar.close)
        revenue = price * pos.shares * (1 - TRANSACTION_COST - SLIPPAGE - STAMP_TAX_SELL)
        pnl = revenue - (pos.avg_cost * pos.shares * (1 + TRANSACTION_COST + SLIPPAGE))
        self.cash += revenue
        self.trade_log.append({
            'date': date, 'action': 'SELL', 'code': pos.code,
            'price': price, 'shares': pos.shares, 'reason': reason,
            'pnl': round(pnl, 2), 'hold_days': pos.hold_days,
            'cash': round(self.cash, 2),
        })
        self.positions.remove(pos)

    def run(self, start: str = "2006-01-01", end: str = "2026-05-22") -> dict:
        df = self.load_data()
        df = df[(df['date'] >= start) & (df['date'] <= end)]
        if len(df) == 0:
            return {"error": "无数据"}

        screener = StockScreener(df)
        dates = sorted(df['date'].unique())
        self.cash = INITIAL_CAPITAL
        self.positions, self.trade_log, self.daily_equity = [], [], []

        last_month = ""
        t0 = time.time()

        for i, date in enumerate(dates):
            d_str = str(date)[:10]
            cur_month = d_str[:7]

            if cur_month != last_month and i > 60:
                last_month = cur_month
                candidates = screener.get_candidates(d_str)
                if candidates:
                    # 先清旧仓再开新仓(月度轮换)
                    day_data = df[df['date'] == date]
                    prices = dict(zip(day_data['code'], day_data['close']))
                    for pos in list(self.positions):
                        if pos.code in prices:
                            bar = day_data[day_data['code'] == pos.code].iloc[0]
                            self.sell_position(pos, bar, 'monthly_rotate', d_str)
                    self.run_monthly(candidates)
                    # 更新买入日志的日期
                    for t in self.trade_log:
                        if t['date'] == '':
                            t['date'] = d_str

            day_data = df[df['date'] == date]
            prices = dict(zip(day_data['code'], day_data['close']))
            bars = {row['code']: row for _, row in day_data.iterrows()}
            self.daily_check(d_str, prices, bars)

            pos_value = sum(
                p.shares * prices.get(p.code, p.avg_cost) for p in self.positions
            )
            total = self.cash + pos_value
            if total > self.peak_equity:
                self.peak_equity = total
            self.daily_equity.append({'date': d_str, 'total': round(total, 2)})

        # 清仓
        last_day = df[df['date'] == dates[-1]]
        final_prices = dict(zip(last_day['code'], last_day['close']))
        for pos in list(self.positions):
            if pos.code in final_prices:
                self.cash += pos.shares * float(final_prices[pos.code])
        self.positions = []

        elapsed = time.time() - t0
        final = self.cash
        ret = (final - INITIAL_CAPITAL) / INITIAL_CAPITAL
        years = max(1, len(dates) / 252)
        cagr = (final / INITIAL_CAPITAL) ** (1 / years) - 1

        sells = [t for t in self.trade_log if t['action'] == 'SELL']
        wins = [s for s in sells if s.get('pnl', 0) > 0]
        dd = 0.0
        peak = INITIAL_CAPITAL
        for e in self.daily_equity:
            if e['total'] > peak:
                peak = e['total']
            d = (e['total'] - peak) / peak if peak > 0 else 0
            if d < dd:
                dd = d

        trend_sells = [s for s in sells if any(
            t.get('code') == s['code'] and t.get('mode') == 'trend'
            for t in self.trade_log if t['action'] == 'BUY'
        )]
        bounce_sells = [s for s in sells if any(
            t.get('code') == s['code'] and t.get('mode') == 'bounce'
            for t in self.trade_log if t['action'] == 'BUY'
        )]

        return {
            'period': f"{start} ~ {end}", 'days': len(dates),
            'final_equity': round(final, 2),
            'total_return_pct': round(ret * 100, 2),
            'cagr_pct': round(cagr * 100, 2),
            'max_drawdown_pct': round(dd * 100, 2),
            'total_trades': len(sells),
            'win_rate_pct': round(len(wins) / len(sells) * 100, 1) if sells else 0,
            'total_pnl': round(sum(s.get('pnl', 0) for s in sells), 2),
            'avg_pnl': round(sum(s.get('pnl', 0) for s in sells) / len(sells), 2) if sells else 0,
            'avg_hold': round(sum(s.get('hold_days', 0) for s in sells) / len(sells), 1) if sells else 0,
            'trend_trades': len(trend_sells),
            'bounce_trades': len(bounce_sells),
            'elapsed_min': round(elapsed / 60, 1),
            'label': self.p['label'],
        }


def print_result(r: dict):
    print(f"\n  {r.get('label','')}")
    print(f"  周期: {r.get('period','')} | {r.get('days',''):,}天 | {r.get('elapsed_min','')}min")
    print(f"  收益率: {r['total_return_pct']:+.2f}% | 年化: {r['cagr_pct']:+.2f}% | 回撤: {r['max_drawdown_pct']:+.2f}%")
    print(f"  交易: {r['total_trades']}笔 | 胜率: {r['win_rate_pct']:.1f}% | 笔均: Y{r['avg_pnl']:+,.2f}")
    print(f"  趋势: {r['trend_trades']}笔 | 反弹: {r['bounce_trades']}笔 | 持仓均: {r['avg_hold']}天")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=str, default="2006-01-01")
    parser.add_argument("--end", type=str, default="2026-05-22")
    parser.add_argument("--group", type=str, default="all", choices=["A","B","C","all"])
    args = parser.parse_args()

    if not os.path.exists(DATA_FILE):
        print(f"[!] 数据文件不存在: {DATA_FILE}")
        print(f"    先运行: python3 convert_etf_to_parquet.py")
        sys.exit(1)

    groups = list(PARAM_GROUPS.keys()) if args.group == "all" else [
        k for k in PARAM_GROUPS if k.startswith(args.group)]

    results = {}
    for g in groups:
        p = PARAM_GROUPS[g]
        print(f"\n{'='*50}")
        print(f"  {p['label']}")
        print(f"{'='*50}")
        engine = SwingBacktest(p)
        r = engine.run(start=args.start, end=args.end)
        if "error" not in r:
            print_result(r)
            results[g] = r

    if len(results) >= 2:
        print(f"\n{'='*50}")
        print(f"  三组对比汇总")
        print(f"{'='*50}")
        print(f"  {'指标':<14} {'A(激进)':<12} {'B(保守)':<12} {'C(折中)':<12}")
        print(f"  {'─'*14} {'─'*12} {'─'*12} {'─'*12}")
        keys = ['total_return_pct', 'cagr_pct', 'max_drawdown_pct', 'win_rate_pct', 'total_trades', 'avg_pnl']
        names = ['总收益率%', '年化%', '最大回撤%', '胜率%', '交易笔数', '笔均盈亏']
        for k, n in zip(keys, names):
            vals = []
            for g in ["A_激进_盈丰", "B_保守_韵衡", "C_折中"]:
                if g in results and k in results[g]:
                    v = results[g][k]
                    vals.append(f"{v:>+11.2f}" if isinstance(v, float) else f"{v:>11}")
                else:
                    vals.append(f"{'N/A':>11}")
            print(f"  {n:<14} {vals[0]} {vals[1]} {vals[2]}")

        # 最佳标记
        best_ret = max(results.items(), key=lambda x: x[1].get('total_return_pct', -999))
        best_dd = max(results.items(), key=lambda x: x[1].get('max_drawdown_pct', -999))
        print(f"\n  最高收益: {best_ret[1]['label']}")
        print(f"  最小回撤: {best_dd[1]['label']}")


if __name__ == "__main__":
    main()
