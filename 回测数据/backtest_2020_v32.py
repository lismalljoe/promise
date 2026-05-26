"""
Promise v3.2 2020年日线回测引擎
3只ETF: 创业板(159915), 军工(512660), 黄金(518880)
"""
import json
import os
import math

# ========== 1. Load Data ==========
base = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---\244638ac-6344-4784-bfd4-1f08dc382548\tool-results"

files = {
    '159915': os.path.join(base, 'mcp-stock-sdk-get_history_kline-1779353616189.txt'),
    '512660': os.path.join(base, 'mcp-stock-sdk-get_history_kline-1779353633163.txt'),
    '518880': os.path.join(base, 'mcp-stock-sdk-get_history_kline-1779353633150.txt'),
}

raw = {}
for code, fp in files.items():
    with open(fp, 'r', encoding='utf-8') as f:
        raw[code] = json.load(f)
    print(f"Loaded {code}: {len(raw[code])} rows, {raw[code][0]['date']} ~ {raw[code][-1]['date']}")

# ========== 2. Align trading days ==========
dates_all = sorted(set(r['date'] for r in raw['159915']))
print(f"Trading days: {len(dates_all)}")

# Build dict: code -> date -> row
data = {}
for code in ['159915', '512660', '518880']:
    data[code] = {r['date']: r for r in raw[code]}

# ========== 3. Compute daily indicators ==========
def calc_ma(prices, n):
    if len(prices) < n:
        return None
    return sum(prices[-n:]) / n

def calc_52w_position(close, highs_52w, lows_52w):
    """52周位置: (close - 52w_low) / (52w_high - 52w_low) * 100"""
    if not highs_52w or not lows_52w:
        return 50.0
    h = max(highs_52w)
    l = min(lows_52w)
    if h == l:
        return 50.0
    return (close - l) / (h - l) * 100

# Pre-compute all indicators
lookback = 250  # ~52 weeks of trading days

for code in ['159915', '512660', '518880']:
    rows = raw[code]
    closes = []
    highs = []
    lows = []
    volumes = []

    for i, r in enumerate(rows):
        closes.append(r['close'])
        highs.append(r['high'])
        lows.append(r['low'])
        volumes.append(r['volume'])

        # MAs
        r['ma5'] = calc_ma(closes, 5)
        r['ma20'] = calc_ma(closes, 20)
        r['ma60'] = calc_ma(closes, 60)

        # 52-week
        start = max(0, i - lookback)
        r['high52w'] = max(highs[start:i+1])
        r['low52w'] = min(lows[start:i+1])
        r['pos52w'] = calc_52w_position(r['close'], highs[start:i+1], lows[start:i+1])

        # Volume MA
        r['vol_ma20'] = calc_ma(volumes, 20)
        r['vol_ratio'] = r['volume'] / r['vol_ma20'] if r['vol_ma20'] and r['vol_ma20'] > 0 else 1.0

        # 5-day / 20-day change
        if i >= 5:
            r['chg5d'] = (r['close'] - closes[i-5]) / closes[i-5] * 100
        else:
            r['chg5d'] = 0
        if i >= 20:
            r['chg20d'] = (r['close'] - closes[i-20]) / closes[i-20] * 100
        else:
            r['chg20d'] = 0

# ========== 4. v3.2 Scoring Engine ==========

def score_a_share_etf(r):
    """七维标准卡: 创业板159915, 军工512660. 满分100"""
    scores = {}

    # 1. 趋势面 (25分)
    trend = 0
    if r['ma5'] and r['ma20'] and r['ma60']:
        if r['close'] > r['ma5']: trend += 4
        if r['close'] > r['ma20']: trend += 4
        if r['close'] > r['ma60']: trend += 4
        if r['ma5'] > r['ma20']: trend += 5
        if r['ma20'] > r['ma60']: trend += 5
        if r['ma5'] > r['ma60']: trend += 3
    scores['trend'] = trend  # 0-25

    # 2. 资金面 (20分) - 用价格动量和量比代理
    capital = 0
    chg5 = r.get('chg5d', 0)
    if chg5 > 5: capital += 10
    elif chg5 > 2: capital += 8
    elif chg5 > 0: capital += 6
    elif chg5 > -3: capital += 4
    elif chg5 > -5: capital += 2
    else: capital += 0

    vol_ratio = r.get('vol_ratio', 1.0)
    if 0.8 <= vol_ratio <= 1.3: capital += 10
    elif vol_ratio > 1.3: capital += 7
    elif vol_ratio > 0.5: capital += 5
    else: capital += 2
    scores['capital'] = min(capital, 20)

    # 3. 估值面 (20分) - 基于52周位置(逆向)
    pos = r['pos52w']
    if pos < 10: valuation = 20
    elif pos < 20: valuation = 18
    elif pos < 30: valuation = 16
    elif pos < 40: valuation = 12
    elif pos < 50: valuation = 10
    elif pos < 60: valuation = 8
    elif pos < 70: valuation = 6
    elif pos < 85: valuation = 4
    else: valuation = 1
    scores['valuation'] = valuation

    # 4. 政策概念面 (10分) - 简化: 20日涨幅正向给分
    chg20 = r.get('chg20d', 0)
    if chg20 > 10: policy = 10
    elif chg20 > 5: policy = 8
    elif chg20 > 0: policy = 6
    elif chg20 > -5: policy = 4
    else: policy = 2
    scores['policy'] = policy

    # 5. 轮动面 (10分) - 相对强弱简化
    rotation = 5  # 中性基准
    if chg20 > 5 and r['ma5'] and r['ma20'] and r['ma5'] > r['ma20']: rotation = 8
    elif chg20 < -5 and r['ma5'] and r['ma20'] and r['ma5'] < r['ma20']: rotation = 2
    scores['rotation'] = rotation

    # 6. 情绪面 (10分) - 波动率代理
    sentiment = 5
    if r['vol_ratio'] > 1.5 and chg5 > 0: sentiment = 8  # 放量上涨=情绪好
    elif r['vol_ratio'] > 1.5 and chg5 < 0: sentiment = 2  # 放量下跌=恐慌
    elif r['vol_ratio'] < 0.6: sentiment = 4  # 缩量=低迷
    scores['sentiment'] = sentiment

    # 7. 外部风险面 (5分)
    external = 3  # 默认中性，2020年COVID会在闸门A处理
    scores['external'] = external

    total = sum(scores.values())
    return total, scores

def score_gold_etf(r):
    """五维修正卡: 黄金ETF 518880. 满分75折算100"""
    scores = {}

    # 趋势面 (30% of 75 = 22.5分)
    trend = 0
    if r['ma5'] and r['ma20'] and r['ma60']:
        if r['close'] > r['ma5']: trend += 4
        if r['close'] > r['ma20']: trend += 4
        if r['close'] > r['ma60']: trend += 5
        if r['ma5'] > r['ma20']: trend += 5
        if r['ma20'] > r['ma60']: trend += 4.5
    scores['trend'] = trend

    # 资金面 (25% of 75 = 18.75分)
    capital = 0
    chg5 = r.get('chg5d', 0)
    if chg5 > 5: capital += 10
    elif chg5 > 2: capital += 7
    elif chg5 > 0: capital += 5
    elif chg5 > -3: capital += 3
    else: capital += 1

    vol_ratio = r.get('vol_ratio', 1.0)
    if 0.8 <= vol_ratio <= 1.3: capital += 8.75
    elif vol_ratio > 1.3: capital += 6
    else: capital += 4
    scores['capital'] = min(capital, 18.75)

    # 估值面 (25% of 75 = 18.75分)
    pos = r['pos52w']
    if pos < 15: valuation = 18.75
    elif pos < 30: valuation = 15
    elif pos < 50: valuation = 12
    elif pos < 70: valuation = 8
    elif pos < 85: valuation = 5
    else: valuation = 2
    scores['valuation'] = valuation

    # 情绪面 (10% of 75 = 7.5分)
    sentiment = 3.75
    if r['vol_ratio'] > 1.5 and chg5 > 0: sentiment = 6
    elif r['vol_ratio'] > 1.5 and chg5 < 0: sentiment = 2
    scores['sentiment'] = sentiment

    # 外部风险面 (10% of 75 = 7.5分)
    external = 4.5
    scores['external'] = external

    total_75 = sum(scores.values())
    total_100 = total_75 / 0.75  # 折算到100
    return total_100, scores

# ========== 5. Gate System ==========

def check_gates(etf_scores, date_str, is_covid_period=False):
    """Check A/B/D/E gates for all ETFs. Returns gate flags."""
    gates = {}

    # Gate A: External risk (COVID in 2020)
    # COVID period: 2020-01-23 (武汉封城) ~ 2020-03-23 (低点), easing after
    gates['A'] = is_covid_period

    # Gate B: Extreme valuation bottom (52w position < 10% for any ETF)
    gates['B'] = {}
    for code, sc in etf_scores.items():
        if sc.get('pos52w', 50) < 10:
            gates['B'][code] = True

    # Gate D: Trend collapse (close < 52w low * 1.02, i.e., near or breaking 52w low)
    gates['D'] = {}
    for code, sc in etf_scores.items():
        if sc.get('close', 0) <= sc.get('low52w', 0) * 1.03:
            gates['D'][code] = True

    # Gate E: Capital extreme outflow (simplified: 5d drop > 10%)
    gates['E'] = {}
    for code, sc in etf_scores.items():
        if sc.get('chg5d', 0) < -10:
            gates['E'][code] = True

    return gates

def is_covid_period(date_str):
    """COVID impact period"""
    if date_str < '2020-01-23': return False
    if date_str > '2020-04-30': return False
    return True

# ========== 6. Position Sizing ==========

def calc_target_weight(total_score, gate_override=None):
    """Map score to target weight. gate_override: 'A'=max30%, 'B'=min30%, 'D'=0%, 'E'=max40%"""
    if gate_override == 'D':
        return 0.0

    if total_score >= 70: base = 0.30
    elif total_score >= 60: base = 0.25
    elif total_score >= 50: base = 0.15
    elif total_score >= 40: base = 0.10
    elif total_score >= 30: base = 0.05
    else: base = 0.0

    if gate_override == 'A':
        base = min(base, 0.0)  # No new buys during COVID peak
    elif gate_override == 'B':
        base = max(base, 0.30)  # Force minimum
    elif gate_override == 'E':
        base = min(base, 0.0)

    return base

# ========== 7. Main Backtest Loop ==========

initial_capital = 20000.0
cash = initial_capital
holdings = {}  # code -> {shares, avg_cost}
trade_log = []
daily_nav = []
weekly_snapshots = []

# Track batch timing
last_buy_date = {}  # code -> date
consecutive_buys = {}  # code -> count

# Date mapping for easy access
dates = dates_all

for di, date_str in enumerate(dates):
    # Skip if no data for any ETF
    if date_str not in data['159915']:
        continue

    covid = is_covid_period(date_str)

    # Get daily indicators for each ETF
    etf_info = {}
    for code in ['159915', '512660', '518880']:
        if date_str in data[code]:
            r = data[code][date_str]
            if r['ma5'] is None:  # Not enough data yet
                continue

            if code in ['159915', '512660']:
                total, dims = score_a_share_etf(r)
            else:
                total, dims = score_gold_etf(r)

            etf_info[code] = {
                'close': r['close'],
                'pos52w': r['pos52w'],
                'low52w': r['low52w'],
                'chg5d': r.get('chg5d', 0),
                'chg20d': r.get('chg20d', 0),
                'vol_ratio': r.get('vol_ratio', 1.0),
                'ma5': r['ma5'],
                'ma20': r['ma20'],
                'total_score': total,
                'dims': dims,
            }

    gates = check_gates(etf_info, date_str, covid)

    # ===== Weekly rebalance (Friday) =====
    # Check if Friday: use date's weekday
    from datetime import datetime
    dt = datetime.strptime(date_str, '%Y-%m-%d')
    is_friday = (dt.weekday() == 4)

    if is_friday and di >= 20:  # Need enough data for indicators
        # Calculate current NAV
        total_value = cash
        for code, h in holdings.items():
            if date_str in data[code]:
                total_value += h['shares'] * data[code][date_str]['close']

        # Determine target weights
        targets = {}
        for code, info in etf_info.items():
            gate_ov = None
            if gates['A']: gate_ov = 'A'
            elif code in gates.get('B', {}): gate_ov = 'B'
            elif code in gates.get('D', {}): gate_ov = 'D'
            elif code in gates.get('E', {}): gate_ov = 'E'
            targets[code] = calc_target_weight(info['total_score'], gate_ov)

        # Normalize: max 30% per ETF, total max 90%
        total_target = sum(targets.values())
        if total_target > 0.90:
            scale = 0.90 / total_target
            targets = {k: v * scale for k, v in targets.items()}

        # Max 30% per ETF
        for code in targets:
            targets[code] = min(targets[code], 0.30)

        # Execute trades (simplified: adjust to target, subject to lot size)
        for code, target_w in targets.items():
            if code not in etf_info:
                continue
            price = etf_info[code]['close']
            target_value = total_value * target_w

            current_shares = holdings.get(code, {}).get('shares', 0)
            current_value = current_shares * price

            # 100 shares = 1 lot
            diff_value = target_value - current_value
            diff_shares = int(diff_value / price / 100) * 100  # Round to lot

            if diff_shares > 0 and cash >= diff_shares * price * 1.0:
                # Buy
                batch_ok = True
                if code in last_buy_date:
                    days_since = di - dates.index(last_buy_date[code])
                    if days_since < 5:
                        batch_ok = False

                if batch_ok:
                    cost = diff_shares * price
                    cash -= cost
                    if code not in holdings:
                        holdings[code] = {'shares': 0, 'cost_basis': 0}
                    total_cost = holdings[code]['cost_basis'] * holdings[code]['shares'] + cost
                    holdings[code]['shares'] += diff_shares
                    holdings[code]['cost_basis'] = total_cost / holdings[code]['shares'] if holdings[code]['shares'] > 0 else 0
                    last_buy_date[code] = date_str

                    trade_log.append({
                        'date': date_str, 'code': code, 'action': 'BUY',
                        'shares': diff_shares, 'price': price, 'amount': cost,
                        'score': etf_info[code]['total_score'],
                    })

            elif diff_shares < 0:
                # Sell
                sell_shares = min(abs(diff_shares), current_shares)
                sell_shares = int(sell_shares / 100) * 100
                if sell_shares > 0:
                    proceeds = sell_shares * price
                    cash += proceeds
                    holdings[code]['shares'] -= sell_shares
                    if holdings[code]['shares'] == 0:
                        del holdings[code]

                    trade_log.append({
                        'date': date_str, 'code': code, 'action': 'SELL',
                        'shares': sell_shares, 'price': price, 'amount': proceeds,
                        'score': etf_info[code]['total_score'],
                    })

        # Record weekly snapshot
        nav = cash
        for code, h in holdings.items():
            if date_str in data[code]:
                nav += h['shares'] * data[code][date_str]['close']

        weekly_snapshots.append({
            'date': date_str,
            'nav': nav,
            'cash': cash,
            'holdings': {k: dict(v) for k, v in holdings.items()},
            'gates': str({k: v for k, v in gates.items() if v}),
        })

    # Daily NAV
    nav = cash
    for code, h in holdings.items():
        if date_str in data[code]:
            nav += h['shares'] * data[code][date_str]['close']
    daily_nav.append({'date': date_str, 'nav': nav})

# ========== 8. Results Calculation ==========
final_nav = daily_nav[-1]['nav'] if daily_nav else initial_capital
total_return = (final_nav - initial_capital) / initial_capital * 100

# Max drawdown
peak = initial_capital
max_dd = 0
for d in daily_nav:
    if d['nav'] > peak:
        peak = d['nav']
    dd = (peak - d['nav']) / peak * 100
    if dd > max_dd:
        max_dd = dd

# Benchmark calculation
# 基准: 创业板35% + 军工15% + 黄金10% + 现金40%
bench_returns = []
for i, d in enumerate(daily_nav):
    if i == 0:
        bench_returns.append(1.0)
        continue
    # Calculate etf returns
    rets = {}
    for code in ['159915', '512660', '518880']:
        if d['date'] in data[code] and daily_nav[i-1]['date'] in data[code]:
            rets[code] = (data[code][d['date']]['close'] / data[code][daily_nav[i-1]['date']]['close'] - 1)
        else:
            rets[code] = 0
    bench_r = 0.35 * rets.get('159915', 0) + 0.15 * rets.get('512660', 0) + 0.10 * rets.get('518880', 0)
    bench_returns.append(bench_returns[-1] * (1 + bench_r))

bench_final = bench_returns[-1] if bench_returns else 1.0
bench_return = (bench_final - 1) * 100

# Trade stats
num_buys = sum(1 for t in trade_log if t['action'] == 'BUY')
num_sells = sum(1 for t in trade_log if t['action'] == 'SELL')

print("\n" + "="*60)
print("Promise v3.2 2020年日线回测结果")
print("="*60)
print(f"初始资金: ¥{initial_capital:,.0f}")
print(f"年末净值: ¥{final_nav:,.2f}")
print(f"收益率: {total_return:+.2f}%")
print(f"最大回撤: {max_dd:.2f}%")
print(f"交易次数: {num_buys+nums_sells} (买入{num_buys} 卖出{num_sells})")
print(f"基准收益率: {bench_return:+.2f}%")
print(f"超额收益: {total_return - bench_return:+.2f}%")
print(f"\n持仓:")
for code, h in holdings.items():
    print(f"  {code}: {h['shares']}股, 成本¥{h['cost_basis']:.3f}")

# Print monthly NAV
print(f"\n月度净值:")
monthly = {}
for d in daily_nav:
    m = d['date'][:7]
    if m not in monthly:
        monthly[m] = d
for m in sorted(monthly.keys()):
    print(f"  {m}: ¥{monthly[m]['nav']:,.2f}")

print(f"\n交易记录:")
for t in trade_log:
    print(f"  {t['date']} {t['action']:4s} {t['code']} {t['shares']}股 @¥{t['price']:.3f} = ¥{t['amount']:,.0f} (评分{t['score']:.0f})")

# ========== 9. Write output file ==========
output_path = r"C:\Users\Administrator\Desktop\A股投资\投委会决策\2026-05-21\日线模拟_2020.md"

with open(output_path, 'w', encoding='utf-8') as f:
    f.write(f"# Promise v3.2 2020年日线回测报告\n\n")
    f.write(f"> 莉莉 | 2026-05-21 | 3只ETF(创业板/军工/黄金)\n\n")
    f.write(f"---\n\n")
    f.write(f"## 结果速览\n\n")
    f.write(f"| 指标 | 值 |\n")
    f.write(f"|------|----|\n")
    f.write(f"| 初始资金 | ¥{initial_capital:,.0f} |\n")
    f.write(f"| **年末净值** | **¥{final_nav:,.2f}** |\n")
    f.write(f"| **收益率** | **{total_return:+.2f}%** |\n")
    f.write(f"| 最大回撤 | {max_dd:.2f}% |\n")
    f.write(f"| 交易总次数 | {num_buys+num_sells} (买入{num_buys}, 卖出{num_sells}) |\n")
    f.write(f"| 基准收益率 | {bench_return:+.2f}% |\n")
    f.write(f"| **超额收益** | **{total_return - bench_return:+.2f}%** |\n\n")

    f.write(f"---\n\n")
    f.write(f"## 月度净值\n\n")
    f.write(f"| 月份 | 净值 |\n")
    f.write(f"|------|------|\n")
    for m in sorted(monthly.keys()):
        f.write(f"| {m} | ¥{monthly[m]['nav']:,.2f} |\n")

    f.write(f"\n---\n\n")
    f.write(f"## 交易明细\n\n")
    f.write(f"| 日期 | 操作 | 标的 | 股数 | 价格 | 金额 | 评分 |\n")
    f.write(f"|------|------|------|------|------|------|------|\n")
    for t in trade_log:
        f.write(f"| {t['date']} | {t['action']} | {t['code']} | {t['shares']} | ¥{t['price']:.3f} | ¥{t['amount']:,.0f} | {t['score']:.0f} |\n")

    f.write(f"\n---\n\n")
    f.write(f"## 最终持仓\n\n")
    if holdings:
        f.write(f"| 标的 | 代码 | 股数 | 成本价 | 市值 |\n")
        f.write(f"|------|------|------|--------|------|\n")
        for code, h in holdings.items():
            if daily_nav and daily_nav[-1]['date'] in data[code]:
                last_px = data[code][daily_nav[-1]['date']]['close']
                mv = h['shares'] * last_px
                f.write(f"| {code} | {code} | {h['shares']} | ¥{h['cost_basis']:.3f} | ¥{mv:,.0f} |\n")
    else:
        f.write(f"空仓\n")

    f.write(f"\n---\n\n")
    f.write(f"*回测引擎: Promise v3.2 日线模拟 | 生成于 2026-05-21*\n")

print(f"\n报告已写入: {output_path}")
print("DONE")
