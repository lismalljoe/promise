"""
PE最低10只等权策略验证脚本
==============================
验证v5.0归档中声称的"PE最低10只等权年化6.5%"

逻辑：
  - 每年指定日期，在全A股中选PE>0且最低的10只股票
  - 等权买入，持有至下一年再平衡
  - 支持年度/半年度/季度换仓
  - 输出：逐年PnL、CAGR、最大回撤、胜率

用法：
  python run_pe_lowest_10.py                  # 年度换仓
  python run_pe_lowest_10.py --period=quarter  # 季度换仓
  python run_pe_lowest_10.py --period=semi     # 半年度换仓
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

INITIAL_CAPITAL = 20_000
COMMISSION = 0.0003
STAMP_TAX = 0.0005

# PE过滤器
PE_MIN = 0          # 排除负PE
PE_MAX = 500        # 排除极端异常值
N_SELECT = 10       # 选10只

# ============================================================
# 数据加载
# ============================================================

def load_industry():
    """加载行业分类，用于ST标记"""
    df = pd.read_csv(INDUSTRY_PATH)
    st_codes = set(df[df['name'].str.contains('ST|退市', na=False)]['ts_code'].tolist())
    return st_codes


def load_pe_for_date(date_str, st_codes):
    """
    加载指定日期的PE数据。
    返回: DataFrame[ts_code, pe, pb] 已过滤NaN/负PE/ST
    """
    path = os.path.join(BASIC_DIR, f'basic_{date_str}.parquet')
    if not os.path.exists(path):
        return None
    df = pd.read_parquet(path)
    df = df[['ts_code', 'pe', 'pb']].copy()
    df['pe'] = pd.to_numeric(df['pe'], errors='coerce')

    # 过滤
    df = df[df['pe'].notna()].copy()
    df = df[(df['pe'] > PE_MIN) & (df['pe'] < PE_MAX)].copy()
    df = df[~df['ts_code'].isin(st_codes)].copy()
    return df


def load_ohlc(stocks, start_date, end_date):
    """
    加载指定股票在日期范围内的OHLC数据。
    用于跟踪买入后的价格变化。
    """
    frames = []
    years = set()
    d = int(start_date[:4])
    while d <= int(end_date[:4]):
        years.add(str(d))
        d += 1
    for y in sorted(years):
        path = os.path.join(DAILY_DIR, f'daily_{y}.parquet')
        if os.path.exists(path):
            df = pd.read_parquet(path)
            df = df[df['ts_code'].isin(stocks)].copy()
            if len(df) > 0:
                df['trade_date'] = df['trade_date'].astype(str)
                frames.append(df)
    if not frames:
        return None
    ohlc = pd.concat(frames, ignore_index=True)
    ohlc = ohlc[ohlc['trade_date'].between(str(start_date), str(end_date))]
    return ohlc


# ============================================================
# 回测核心
# ============================================================

def get_rebalance_dates(start_year, end_year, period='year'):
    """
    生成再平衡日期列表。
    period='year': 每年6月最后一个交易日（半年报基本出齐）
    period='semi': 每年6月和12月最后一个交易日
    period='quarter': 3/6/9/12月最后一个交易日
    """
    # 先搜集所有可用交易日
    all_dates = set()
    for y in range(start_year, end_year + 1):
        path = os.path.join(BASIC_DIR, f'basic_{y}0104.parquet')
        # 找每年第一个交易日附近的日期
        files = sorted([f for f in os.listdir(BASIC_DIR) if f.startswith(f'basic_{y}')])
        for f in files:
            d = f.replace('basic_', '').replace('.parquet', '')
            all_dates.add(d)

    all_dates = sorted(all_dates)

    if period == 'year':
        # 每年6月最后一个交易日
        target_months = ['06']
    elif period == 'semi':
        target_months = ['06', '12']
    elif period == 'quarter':
        target_months = ['03', '06', '09', '12']
    else:
        target_months = ['06']

    rebalance_dates = []
    for y in range(start_year, end_year + 1):
        for m in target_months:
            # 找该月最后一个在all_dates中的交易日
            month_dates = [d for d in all_dates if d.startswith(f'{y}{m}')]
            if month_dates:
                rebalance_dates.append(month_dates[-1])

    return rebalance_dates


def run_backtest(start_year=2012, end_year=2025, period='year'):
    """运行PE最低10只等权策略回测"""

    st_codes = load_industry()
    rebalance_dates = get_rebalance_dates(start_year, end_year, period)

    print(f'PE最低{N_SELECT}只等权策略 — {period}换仓')
    print(f'  回测区间: {start_year}-{end_year}')
    print(f'  再平衡日: {len(rebalance_dates)}次')
    print()

    # 逐年回测
    capital = INITIAL_CAPITAL
    yearly_results = []
    all_trades = []

    for idx in range(len(rebalance_dates) - 1):
        buy_date = rebalance_dates[idx]
        sell_date = rebalance_dates[idx + 1]
        year_label = buy_date[:4]

        # 选股：PE最低N只
        pe_df = load_pe_for_date(buy_date, st_codes)
        if pe_df is None or len(pe_df) < N_SELECT:
            print(f'  {year_label}: PE数据不足({len(pe_df) if pe_df is not None else 0}只), 跳过')
            yearly_results.append({
                'year': int(year_label), 'trades': 0, 'total_pnl': 0,
                'return_pct': 0.0, 'win_rate': 0
            })
            continue

        selected = pe_df.nsmallest(N_SELECT, 'pe')
        selected_codes = selected['ts_code'].tolist()
        avg_pe = selected['pe'].mean()

        # 每只等权分配资金
        capital_per_stock = capital / N_SELECT

        # 加载买入日和卖出日价格
        buy_ohlc = load_ohlc(selected_codes, buy_date, buy_date)
        sell_ohlc = load_ohlc(selected_codes, sell_date, sell_date)

        if buy_ohlc is None or sell_ohlc is None:
            print(f'  {year_label}: OHLC数据不足, 跳过')
            continue

        # 买入
        buy_prices = {}
        for code in selected_codes:
            row = buy_ohlc[buy_ohlc['ts_code'] == code]
            if len(row) > 0:
                buy_prices[code] = row['close'].values[0]

        # 卖出
        sell_prices = {}
        for code in selected_codes:
            row = sell_ohlc[sell_ohlc['ts_code'] == code]
            if len(row) > 0:
                sell_prices[code] = row['close'].values[0]

        # 计算收益
        total_pnl = 0
        wins = 0
        trades = 0
        for code in selected_codes:
            if code in buy_prices and code in sell_prices:
                bp = buy_prices[code]
                sp = sell_prices[code]
                if bp > 0 and sp > 0:
                    shares = int(capital_per_stock / bp / 100) * 100
                    if shares == 0:
                        shares = 100  # 至少买1手
                    cost = shares * bp
                    # 买入佣金
                    comm_buy = max(cost * COMMISSION, 5)
                    # 卖出
                    revenue = shares * sp
                    comm_sell = max(revenue * COMMISSION, 5)
                    tax = revenue * STAMP_TAX
                    pnl = revenue - cost - comm_buy - comm_sell - tax
                    total_pnl += pnl
                    trades += 1
                    if pnl > 0:
                        wins += 1
                    all_trades.append({
                        'ts_code': code, 'buy_date': buy_date, 'sell_date': sell_date,
                        'buy_price': round(bp, 2), 'sell_price': round(sp, 2),
                        'shares': shares, 'pnl': round(pnl, 2)
                    })

        win_rate = wins / trades * 100 if trades > 0 else 0
        ret_pct = total_pnl / capital * 100

        total_pnl_int = int(round(total_pnl))
        yearly_results.append({
            'year': int(year_label),
            'trades': trades,
            'avg_pe': round(avg_pe, 1),
            'win_rate': round(win_rate, 1),
            'total_pnl': total_pnl_int,
            'return_pct': round(ret_pct, 2),
        })

        capital += total_pnl

        status = '赢' if total_pnl > 0 else '亏'
        print(f'  {year_label}: {trades}笔, 胜率{win_rate:.0f}%, PnL{total_pnl_int:+d}, '
              f'收益{ret_pct:+.2f}%, 平均PE={avg_pe:.0f} [{status}]')

    # 汇总
    n_years = len(yearly_results)
    total_pnl = sum(r['total_pnl'] for r in yearly_results)
    final_equity = INITIAL_CAPITAL + total_pnl
    ratio = final_equity / INITIAL_CAPITAL
    if ratio > 0:
        cagr = (pow(ratio, 1 / n_years) - 1) * 100 if n_years > 0 else 0
    else:
        cagr = -100.0

    win_years = sum(1 for r in yearly_results if r['total_pnl'] > 0)
    avg_wr = sum(r['win_rate'] for r in yearly_results if r['trades'] > 0) / max(1, sum(1 for r in yearly_results if r['trades'] > 0))

    print()
    print(f'{"="*60}')
    print(f'PE最低{N_SELECT}只等权 — {period}换仓 — {start_year}-{end_year}')
    print(f'{"="*60}')
    print(f'  总PnL: {total_pnl:+d}元')
    print(f'  终值: {final_equity:.0f}元')
    print(f'  CAGR: {cagr:+.2f}%')
    print(f'  盈利年: {win_years}/{n_years}')
    print(f'  年均胜率: {avg_wr:.1f}%')
    print(f'  总交易: {sum(r["trades"] for r in yearly_results)}笔')

    # 保存
    out = {
        'mode': f'pe_lowest_{N_SELECT}_{period}',
        'years': n_years,
        'total_pnl': total_pnl,
        'final_equity': round(final_equity),
        'cagr': round(cagr, 2),
        'win_years': f'{win_years}/{n_years}',
        'avg_win_rate': round(avg_wr, 1),
        'yearly': yearly_results,
        'trades': all_trades,
    }
    out_path = f'reversal_results_hold40_pe_lowest_{period}.json'
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f'  已保存至 {out_path}')
    print()

    return out


# ============================================================
# 主入口
# ============================================================

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='PE最低10只等权策略验证')
    parser.add_argument('--period', default='year', choices=['year', 'semi', 'quarter'],
                        help='换仓频率: year(年)/semi(半年)/quarter(季)')
    parser.add_argument('--start', type=int, default=2012, help='起始年份')
    parser.add_argument('--end', type=int, default=2025, help='结束年份')
    args = parser.parse_args()

    print(f'{"="*60}')
    print(f'PE最低{N_SELECT}只等权策略 — {args.period}换仓 | {args.start}-{args.end}')
    print(f'{"="*60}')
    print(f'过滤器: PE>{PE_MIN}, PE<{PE_MAX}, 排除ST')
    print(f'初始资金: {INITIAL_CAPITAL:,}元')
    print()

    results = run_backtest(args.start, args.end, args.period)
