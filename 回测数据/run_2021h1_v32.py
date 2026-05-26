#!/usr/bin/env python3
"""
Promise v3.2 体系 · 2021年1-6月 日线模拟
==========================================
5只ETF: 创业板(159915), 军工(512660), 黄金(518880), 新能源车(515030), 创新药(159992)
周五调仓, 初始¥20,000
"""
import json, os, math
from datetime import datetime, timedelta

# ============================================================
# 配置
# ============================================================
INITIAL_CAPITAL = 20000.0
SINGLE_ETF_CAP = 0.30      # 单只上限30%
TRADING_COST = 0.0005       # 交易成本0.05%

ETF_DEFS = {
    "159915": {"name": "创业板",   "type": "A", "available_from": "2021-01-01"},
    "512660": {"name": "军工",     "type": "A", "available_from": "2021-01-01"},
    "518880": {"name": "黄金",     "type": "nonA", "available_from": "2021-01-01"},
    "515030": {"name": "新能源车", "type": "A", "available_from": "2021-03-01"},
    "159992": {"name": "创新药",   "type": "A", "available_from": "2021-04-01"},
}

DATA_DIR = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---\244638ac-6344-4784-bfd4-1f08dc382548\tool-results"
FILE_MAP = {
    "159915": "mcp-stock-sdk-get_history_kline-1779353706740.txt",
    "512660": "mcp-stock-sdk-get_history_kline-1779353744173.txt",
    "518880": "mcp-stock-sdk-get_history_kline-1779353743936.txt",
    "515030": "mcp-stock-sdk-get_history_kline-1779353743924.txt",
    "159992": "mcp-stock-sdk-get_history_kline-1779353706895.txt",
}

OUTPUT_PATH = r"C:\Users\Administrator\Desktop\A股投资\投委会决策\2026-05-21\日线模拟_2021H1.md"
END_DATE = "2021-06-30"

# ============================================================
# 1. 数据加载
# ============================================================
def load_etf_data(code):
    filepath = os.path.join(DATA_DIR, FILE_MAP[code])
    with open(filepath, 'r', encoding='utf-8') as f:
        raw = json.load(f)
    raw.sort(key=lambda x: x['date'])
    data = [r for r in raw if "2021-01-01" <= r['date'] <= END_DATE]
    return data

def load_all():
    etf_data = {}
    for code in FILE_MAP:
        print(f"  加载 {code} {ETF_DEFS[code]['name']}...")
        data = load_etf_data(code)
        if data:
            etf_data[code] = data
            print(f"    -> {len(data)} 条, {data[0]['date']} ~ {data[-1]['date']}")
    return etf_data

# ============================================================
# 2. 指标计算
# ============================================================
def calc_ma(values, n):
    if len(values) < n:
        return None
    return sum(values[-n:]) / n

def compute_indicators(data):
    result = []
    closes, highs, lows, volumes = [], [], [], []
    for i, row in enumerate(data):
        closes.append(row['close'])
        highs.append(row['high'])
        lows.append(row['low'])
        volumes.append(row['volume'])

        ma5 = calc_ma(closes, 5)
        ma20 = calc_ma(closes, 20)
        ma60 = calc_ma(closes, 60)

        # 52周位置
        lb = min(252, len(closes))
        h52 = max(highs[-lb:])
        l52 = min(lows[-lb:])
        pos_52w = (closes[-1] - l52) / (h52 - l52) * 100 if h52 != l52 else 50

        # 量比 (近4周 vs 近12周)
        vol_4w_avg = sum(volumes[-20:]) / min(20, len(volumes[-20:])) if len(volumes) >= 5 else 1
        vol_12w_avg = sum(volumes[-60:]) / min(60, len(volumes[-60:])) if len(volumes) >= 60 else vol_4w_avg
        vol_ratio = vol_4w_avg / vol_12w_avg if vol_12w_avg > 0 else 1.0

        result.append({
            **row,
            'ma5': ma5, 'ma20': ma20, 'ma60': ma60,
            'pos_52w': pos_52w, 'vol_ratio': vol_ratio,
            'high_52w': h52, 'low_52w': l52,
        })
    return result

# ============================================================
# 3. v3.2 七维评分
# ============================================================
def score_trend(ind):
    ma5, ma20, ma60 = ind['ma5'], ind['ma20'], ind['ma60']
    close = ind['close']
    if ma5 is None or ma20 is None:
        return 12
    if ma60 and ma5 and ma20 and close > ma5 > ma20 > ma60:
        return 23
    elif ma5 > ma20:
        return 20
    elif ma5 > ma20 and ma60 and ma5 > ma60:
        return 18
    elif abs(ma5 - ma20) / ma20 < 0.02:
        return 14
    elif ma5 < ma20 and (not ma60 or ma5 > ma60):
        return 10
    elif ma60 and ma5 < ma20 < ma60:
        return 5
    elif ma60 and close < ma5 < ma20 < ma60:
        return 3
    return 10

def score_fund_flow(ind):
    vr = ind['vol_ratio']
    if vr > 1.5: return 23
    elif vr > 1.3: return 20
    elif vr > 1.1: return 17
    elif vr > 0.9: return 14
    elif vr > 0.7: return 11
    elif vr > 0.5: return 7
    return 3

def score_valuation(ind):
    pos = ind['pos_52w']
    if pos < 10: return 15
    elif pos < 20: return 13
    elif pos < 30: return 11
    elif pos < 40: return 9
    elif pos < 50: return 7
    elif pos < 65: return 5
    elif pos < 80: return 3
    elif pos < 90: return 1
    return 0

def score_policy_sector(date_str, etf_name):
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month
    # 2021H1政策: 碳中和元年(3月两会高峰), 流动性边际收紧
    if etf_name == "创业板":
        if m <= 2: return 12
        elif m <= 5: return 12
        else: return 10  # 6月监管微调
    elif etf_name == "军工":
        return 13  # 全年国防预算稳定
    elif etf_name == "黄金":
        if m <= 3: return 9
        else: return 10  # 通胀交易
    elif etf_name == "新能源车":
        return 14  # 碳中和主线最强政策
    elif etf_name == "创新药":
        if m <= 5: return 10
        else: return 9  # 集采压力渐增
    return 10

def score_rotation(ind, etf_name):
    pos = ind['pos_52w']
    if pos > 70: return 7
    elif pos < 30: return 8
    return 5

def score_sentiment(date_str):
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month
    # 2021H1情绪: 1月开门红→2月春节后抱团瓦解暴跌→3月恐慌→4-5月修复→6月震荡
    if m == 1: return 4
    elif m == 2: return 2
    elif m == 3: return 1
    elif m <= 5: return 3
    else: return 3

def score_external_risk(date_str):
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month
    # 2021H1: 美债收益率飙升(Q1)→缓和(Q2)
    if m <= 2: return 3
    elif m <= 3: return 2
    else: return 4

def score_etf_a(ind, etf_name, date_str):
    trend = score_trend(ind)
    fund = score_fund_flow(ind)
    val = score_valuation(ind)
    policy = score_policy_sector(date_str, etf_name)
    rotation = score_rotation(ind, etf_name)
    sentiment = score_sentiment(date_str)
    external = score_external_risk(date_str)
    total = trend + fund + val + policy + rotation + sentiment + external
    return {
        'trend': trend, 'fund': fund, 'valuation': val,
        'policy': policy, 'rotation': rotation, 'sentiment': sentiment,
        'external': external, 'total': total,
        'pos_52w': ind['pos_52w'], 'vol_ratio': ind['vol_ratio'],
        'ma5': ind['ma5'], 'ma20': ind['ma20'], 'ma60': ind['ma60'],
        'close': ind['close'], 'low_52w': ind.get('low_52w', 0),
    }

def score_etf_gold(ind, date_str):
    trend = score_trend(ind) * 30 / 25
    fund = score_fund_flow(ind) * 25 / 25
    val = score_valuation(ind) * 25 / 15
    sentiment = score_sentiment(date_str) * 10 / 5
    external = score_external_risk(date_str) * 10 / 5
    total = trend + fund + val + sentiment + external
    return {
        'trend': round(trend, 1), 'fund': round(fund, 1), 'valuation': round(val, 1),
        'policy': 0, 'rotation': 0, 'sentiment': round(sentiment, 1),
        'external': round(external, 1), 'total': round(total, 1),
        'pos_52w': ind['pos_52w'], 'vol_ratio': ind['vol_ratio'],
        'ma5': ind['ma5'], 'ma20': ind['ma20'], 'ma60': ind['ma60'],
        'close': ind['close'], 'low_52w': ind.get('low_52w', 0),
    }

# ============================================================
# 4. v3.2 修正 + 闸门
# ============================================================
def apply_corrections(sc):
    total = sc['total']
    pos = sc['pos_52w']
    val = sc['valuation']
    fund = sc['fund']
    policy = sc.get('policy', 0)
    sentiment = sc['sentiment']
    external = sc['external']
    vr = sc.get('vol_ratio', 1.0)
    corrections = []
    bonus = 0

    # 修正1: 估值0限制器 (pos>90, total>60 -> cap=60)
    if pos > 90 and total > 60:
        excess = total - 60
        bonus -= excess
        corrections.append(f"估值0限制: {total:.0f}→60")

    # 修正2: 双底超配 (估值>=12 + 资金>=18 + 总分<60 -> +15)
    if val >= 12 and fund >= 18 and (total + bonus) < 60:
        bonus += 15
        corrections.append("双底超配+15")

    # 修正4: 情绪反转 (情绪<=1 + 估值>=12 -> +3)
    if sentiment <= 1 and val >= 12:
        bonus += 3
        corrections.append("情绪反转+3")

    # 修正5: 外部冲击修正 (外部<=1 + 政策>=10 -> +10)
    if external <= 2 and policy >= 10:
        bonus += 10
        corrections.append("外部冲击修正+10")

    # 修正8: 底部卖压衰竭 (pos<20 + 量比<0.85 -> 资金+8)
    if pos < 20 and vr < 0.85:
        bonus += 8
        corrections.append("卖压衰竭+8")

    final = max(5, min(100, total + bonus))
    sc['corrections'] = corrections
    sc['final_total'] = round(final, 1)
    return sc

def check_gates(sc):
    pos = sc['pos_52w']
    external = sc['external']
    close = sc['close']
    low52 = sc.get('low_52w', 0)
    ma5 = sc.get('ma5')
    ma20 = sc.get('ma20')
    policy = sc.get('policy', 0)
    gates = {}
    cap = 1.0
    min_pos = 0.0

    # A: 外部风险
    if external <= 1: cap, gates['A'] = min(cap, 0.30), '上限30%'
    elif external <= 2: cap, gates['A'] = min(cap, 0.50), '上限50%'

    # B: 52w<10% -> 下限30%
    if pos < 10: min_pos, gates['B'] = max(min_pos, 0.30), '下限30%'

    # C: pos>95+MA死叉+缩量+政策弱
    if pos > 95 and ma5 and ma20 and ma5 < ma20 and policy < 6:
        cap, gates['C'] = min(cap, 0.40), '上限40%'

    # D: 跌破52w低点
    if low52 > 0 and close < low52 * 0.99:
        cap, gates['D'] = 0.0, '空仓!'

    # E: pos>85 -> 上限40%
    if pos > 85: cap, gates['E'] = min(cap, 0.40), '上限40%'

    sc['gates'] = gates
    sc['gate_cap'] = cap
    sc['gate_min_pos'] = min_pos
    return sc

# ============================================================
# 5. 调仓决策
# ============================================================
def decide_target(sc, total_nav):
    fs = sc['final_total']
    cap = sc['gate_cap']
    min_pos = sc['gate_min_pos']

    if fs >= 75: tp = 0.80
    elif fs >= 60: tp = 0.65
    elif fs >= 45: tp = 0.50
    elif fs >= 30: tp = 0.30
    else: tp = 0.10

    tp = min(tp, cap, SINGLE_ETF_CAP)
    tp = max(tp, min_pos)
    return total_nav * tp, tp

def generate_trades(holdings, all_scores, cash, total_nav, date_str):
    trades = []
    # 强制清仓(闸门D)
    for code, sc in all_scores.items():
        if 'D' in sc.get('gates', {}) and code in holdings:
            price = sc['close']
            trades.append({
                'code': code, 'name': ETF_DEFS[code]['name'],
                'action': 'SELL', 'shares': holdings[code]['shares'],
                'price': price, 'reason': '闸门D强制清仓'
            })

    # 计算目标
    targets = {}
    for code, sc in all_scores.items():
        amt, pct = decide_target(sc, total_nav)
        targets[code] = {'amount': amt, 'pct': pct, 'score': sc['final_total']}

    # 排序: 高分优先
    sorted_t = sorted(targets.items(), key=lambda x: x[1]['score'], reverse=True)

    # 总仓位上限85%
    total_t = sum(t['amount'] for _, t in sorted_t)
    if total_t > total_nav * 0.85:
        scale = (total_nav * 0.85) / total_t
        for _, t in targets.items():
            t['amount'] *= scale

    # 生成买卖
    for code, t in targets.items():
        if code not in all_scores: continue
        sc = all_scores[code]
        price = sc['close']
        target_shares = max(0, int(t['amount'] / (price * 100)))
        current_shares = holdings.get(code, {}).get('shares', 0)
        diff = target_shares - current_shares

        if diff > 0 and sc['final_total'] >= 50:
            trades.append({
                'code': code, 'name': ETF_DEFS[code]['name'],
                'action': 'BUY', 'shares': diff, 'price': price,
                'reason': f"评分{sc['final_total']:.0f} {' '.join(sc.get('corrections',[]))}"
            })
        elif diff < -1:
            sell_shares = -diff
            trades.append({
                'code': code, 'name': ETF_DEFS[code]['name'],
                'action': 'SELL', 'shares': sell_shares, 'price': price,
                'reason': f"评分{sc['final_total']:.0f}减仓"
            })
    return trades

# ============================================================
# 6. 主模拟循环
# ============================================================
def run_simulation(etf_data_all):
    # 收集所有日期
    all_dates = set()
    for code, data in etf_data_all.items():
        for row in data:
            all_dates.add(row['date'])
    all_dates = sorted(all_dates)

    # 计算指标
    print("\n计算技术指标...")
    etf_indicators = {}
    for code, data in etf_data_all.items():
        etf_indicators[code] = compute_indicators(data)
        print(f"  {code} {ETF_DEFS[code]['name']}: {len(etf_indicators[code])}条")

    # 日期->指标索引
    date_indicators = {}
    for code, inds in etf_indicators.items():
        avail = ETF_DEFS[code]['available_from']
        for ind in inds:
            if ind['date'] >= avail:
                date_indicators.setdefault(ind['date'], {})[code] = ind

    # 状态
    cash = INITIAL_CAPITAL
    holdings = {}
    trade_log = []
    nav_history = []
    peak_nav = INITIAL_CAPITAL
    max_dd = 0

    print(f"\n模拟 {all_dates[0]} ~ {all_dates[-1]}, {len(all_dates)}个交易日...")

    for i, date_str in enumerate(all_dates):
        if date_str not in date_indicators: continue

        day_indicators = date_indicators[date_str]
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        is_friday = (dt.weekday() == 4)

        # 评分
        day_scores = {}
        for code, ind in day_indicators.items():
            ed = ETF_DEFS[code]
            if ed['type'] == 'nonA':
                sc = score_etf_gold(ind, date_str)
            else:
                sc = score_etf_a(ind, ed['name'], date_str)
            sc = apply_corrections(sc)
            sc = check_gates(sc)
            day_scores[code] = sc

        # 计算NAV
        nav = cash
        for code, h in holdings.items():
            if code in day_indicators:
                nav += h['shares'] * day_indicators[code]['close'] * 100

        if nav > peak_nav: peak_nav = nav
        dd = (peak_nav - nav) / peak_nav if peak_nav > 0 else 0
        max_dd = max(max_dd, dd)
        nav_history.append({'date': date_str, 'nav': nav, 'cash': cash, 'dd': dd})

        # 周五调仓
        if is_friday:
            trades = generate_trades(holdings, day_scores, cash, nav, date_str)
        else:
            # 闸门D即时响应
            trades = []
            for code, sc in day_scores.items():
                if 'D' in sc.get('gates', {}) and code in holdings:
                    if not any(t['code'] == code for t in trades):
                        trades.append({
                            'code': code, 'name': ETF_DEFS[code]['name'],
                            'action': 'SELL', 'shares': holdings[code]['shares'],
                            'price': sc['close'], 'reason': '闸门D即时清仓'
                        })

        # 执行交易
        for trade in trades:
            code = trade['code']
            if trade['action'] == 'BUY':
                cost = trade['shares'] * trade['price'] * 100 * (1 + TRADING_COST)
                if cost <= cash:
                    cash -= cost
                    if code in holdings:
                        old_s = holdings[code]['shares']
                        old_c = holdings[code]['cost']
                        ns = old_s + trade['shares']
                        holdings[code] = {'shares': ns,
                            'cost': (old_c * old_s + trade['price'] * trade['shares']) / ns}
                    else:
                        holdings[code] = {'shares': trade['shares'], 'cost': trade['price']}
                    trade_log.append({**trade, 'date': date_str, 'amount': cost})
            elif trade['action'] == 'SELL':
                if code in holdings:
                    ss = min(trade['shares'], holdings[code]['shares'])
                    proceeds = ss * trade['price'] * 100 * (1 - TRADING_COST)
                    cash += proceeds
                    holdings[code]['shares'] -= ss
                    if holdings[code]['shares'] == 0:
                        del holdings[code]
                    trade_log.append({**trade, 'date': date_str, 'amount': proceeds, 'shares': ss})

    # 最终NAV
    final_nav = cash
    last_date = all_dates[-1]
    for code, h in holdings.items():
        if last_date in date_indicators and code in date_indicators[last_date]:
            final_nav += h['shares'] * date_indicators[last_date][code]['close'] * 100
        else:
            final_nav += h['shares'] * h['cost'] * 100

    total_return = (final_nav / INITIAL_CAPITAL - 1) * 100
    years = (datetime.strptime(all_dates[-1], "%Y-%m-%d") - datetime.strptime(all_dates[0], "%Y-%m-%d")).days / 365.25

    # 日均收益->年化波动率
    daily_returns = []
    for i in range(1, len(nav_history)):
        r = nav_history[i]['nav'] / nav_history[i-1]['nav'] - 1
        daily_returns.append(r)
    daily_vol = (sum((r - sum(daily_returns)/len(daily_returns))**2 for r in daily_returns) / len(daily_returns))**0.5 if daily_returns else 0
    annual_vol = daily_vol * (252**0.5)

    return {
        'final_nav': final_nav,
        'total_return': total_return,
        'max_drawdown': max_dd * 100,
        'annual_vol': annual_vol * 100,
        'trade_log': trade_log,
        'nav_history': nav_history,
        'holdings_end': holdings,
        'cash_end': cash,
        'start_date': all_dates[0],
        'end_date': all_dates[-1],
    }

# ============================================================
# 7. 基准计算（等权）
# ============================================================
def calc_benchmark(etf_data_all):
    all_dates = set()
    for code, data in etf_data_all.items():
        for row in data:
            all_dates.add(row['date'])
    all_dates = sorted(all_dates)

    start_prices = {}
    bench_nav = []
    for date_str in all_dates:
        daily_vals = []
        for code, data in etf_data_all.items():
            avail = ETF_DEFS[code]['available_from']
            if date_str < avail: continue
            for row in data:
                if row['date'] == date_str:
                    if code not in start_prices:
                        for r in data:
                            if r['date'] >= avail:
                                start_prices[code] = r['close']
                                break
                    if code in start_prices and start_prices[code] > 0:
                        daily_vals.append(row['close'] / start_prices[code])
                    break
        if daily_vals:
            bench_nav.append({'date': date_str, 'nav': INITIAL_CAPITAL * sum(daily_vals) / len(daily_vals)})
    return bench_nav

# ============================================================
# 8. 报告输出
# ============================================================
def write_report(result, bench_nav, etf_data_all):
    bench_return = 0
    if bench_nav and len(bench_nav) > 1:
        bench_return = (bench_nav[-1]['nav'] / bench_nav[0]['nav'] - 1) * 100

    lines = []
    lines.append("# Promise v3.2 体系 · 2021年1-6月 日线模拟交易报告\n\n")
    lines.append(f"> 生成日期: 2026-05-21 | 模拟引擎: Python v3.2 日线级\n")
    lines.append(f"> 初始资金: {INITIAL_CAPITAL:,.0f}元 | 模拟周期: {result['start_date']} ~ {result['end_date']}\n")
    lines.append(f"> ETF池: 创业板(159915)、军工(512660)、黄金(518880)、新能源车(515030)、创新药(159992)\n\n")
    lines.append("---\n\n")

    # 一、绩效总表
    lines.append("## 一、半年绩效总表\n\n")
    lines.append("| 指标 | 数值 |\n")
    lines.append("|------|------|\n")
    lines.append(f"| 期初净值 | {INITIAL_CAPITAL:,.0f}元 |\n")
    lines.append(f"| **半年末净值** | **{result['final_nav']:,.0f}元** |\n")
    lines.append(f"| 累计收益率 | **{result['total_return']:+.1f}%** |\n")
    lines.append(f"| **最大回撤** | **-{result['max_drawdown']:.1f}%** |\n")
    lines.append(f"| 年化波动率 | {result['annual_vol']:.1f}% |\n")
    lines.append(f"| 总交易次数 | {len(result['trade_log'])}笔 |\n")
    lines.append(f"| 期末持仓ETF数 | {len(result['holdings_end'])}只 |\n")
    lines.append(f"| 期末现金 | {result['cash_end']:,.0f}元 |\n")
    lines.append(f"| 等权基准收益 | {bench_return:+.1f}% |\n")
    lines.append(f"| **超额收益** | **{result['total_return'] - bench_return:+.1f}%** |\n\n")
    lines.append("---\n\n")

    # 二、净值变化
    lines.append("## 二、净值变化（月度快照）\n\n")
    lines.append("| 日期 | 净值 | 现金 | 持仓市值 | 回撤 |\n")
    lines.append("|------|------|------|----------|------|\n")
    shown = set()
    for e in result['nav_history']:
        m = e['date'][:7]
        if m not in shown:
            shown.add(m)
            holdings_val = e['nav'] - e['cash']
            lines.append(f"| {e['date']} | {e['nav']:,.0f} | {e['cash']:,.0f} | {holdings_val:,.0f} | -{e['dd']*100:.1f}% |\n")
    # 最后一天
    last = result['nav_history'][-1]
    if last['date'][:7] not in shown:
        hv = last['nav'] - last['cash']
        lines.append(f"| {last['date']} | {last['nav']:,.0f} | {last['cash']:,.0f} | {hv:,.0f} | -{last['dd']*100:.1f}% |\n")
    lines.append("\n---\n\n")

    # 三、交易记录
    lines.append("## 三、交易记录\n\n")
    lines.append("| 日期 | 标的 | 方向 | 手数 | 成交价 | 金额 | 原因 |\n")
    lines.append("|------|------|------|------|--------|------|------|\n")
    for t in result['trade_log']:
        action = "买入" if t['action'] == 'BUY' else "卖出"
        lines.append(f"| {t['date']} | {t['name']}({t['code']}) | {action} | {t['shares']} | {t['price']:.3f} | {t['amount']:,.0f} | {t.get('reason','')} |\n")
    if not result['trade_log']:
        lines.append("| — | — | — | — | — | — | (无交易) |\n")
    lines.append("\n---\n\n")

    # 四、期末持仓
    lines.append("## 四、半年末持仓\n\n")
    lines.append("| 标的 | 代码 | 手数 | 成本价 | 现价 | 市值 | 盈亏 |\n")
    lines.append("|------|------|------|--------|------|------|------|\n")
    last_date = result['end_date']
    for code, h in result['holdings_end'].items():
        name = ETF_DEFS[code]['name']
        final_price = h['cost']
        if code in etf_data_all:
            for row in etf_data_all[code]:
                if row['date'] <= last_date:
                    final_price = row['close']
        mv = h['shares'] * final_price * 100
        pnl = (final_price - h['cost']) / h['cost'] * 100
        lines.append(f"| {name} | {code} | {h['shares']} | {h['cost']:.3f} | {final_price:.3f} | {mv:,.0f} | {pnl:+.1f}% |\n")
    lines.append(f"| 现金 | — | — | — | — | {result['cash_end']:,.0f} | — |\n")
    lines.append(f"| **合计** | | | | | **{result['final_nav']:,.0f}** | |\n")
    lines.append("\n---\n\n")

    # 五、各ETF半年表现
    lines.append("## 五、各ETF半年实际涨跌幅\n\n")
    lines.append("| ETF | 代码 | 首日价 | 半年末价 | 半年涨跌 | 52周高 | 52周低 | 半年振幅 |\n")
    lines.append("|-----|------|--------|----------|----------|--------|--------|----------|\n")
    for code, data in etf_data_all.items():
        name = ETF_DEFS[code]['name']
        first = None
        last_p = None
        high_p = 0
        low_p = 999999
        for row in data:
            if row['date'] >= ETF_DEFS[code]['available_from']:
                if first is None: first = row['close']
                last_p = row['close']
                high_p = max(high_p, row['close'])
                low_p = min(low_p, row['close'])
        if first and last_p:
            chg = (last_p / first - 1) * 100
            amp = (high_p / low_p - 1) * 100
            lines.append(f"| {name} | {code} | {first:.3f} | {last_p:.3f} | {chg:+.1f}% | {high_p:.3f} | {low_p:.3f} | {amp:.1f}% |\n")
    lines.append("\n---\n\n")

    # 六、总结
    lines.append("## 六、模拟总结\n\n")
    lines.append(f"- **半年收益率**: {result['total_return']:+.1f}%\n")
    lines.append(f"- **vs 等权基准**: {result['total_return'] - bench_return:+.1f}%超额\n")
    lines.append(f"- **最大回撤**: -{result['max_drawdown']:.1f}%\n")
    lines.append(f"- **交易次数**: {len(result['trade_log'])}笔\n")
    lines.append(f"- **半年末净值**: {result['final_nav']:,.0f}元\n")
    lines.append("\n---\n\n")
    lines.append("*Promise机构 · v3.2日线模拟 · 2026-05-21 · 自动生成*\n")

    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        f.writelines(lines)

    print(f"\n报告已写入: {OUTPUT_PATH}")
    print(f"\n{'='*50}")
    print(f"半年末净值: {result['final_nav']:,.0f}元")
    print(f"累计收益率: {result['total_return']:+.1f}%")
    print(f"最大回撤: -{result['max_drawdown']:.1f}%")
    print(f"交易次数: {len(result['trade_log'])}笔")
    print(f"基准收益: {bench_return:+.1f}%")
    print(f"超额收益: {result['total_return'] - bench_return:+.1f}%")
    print(f"{'='*50}")

# ============================================================
# 主程序
# ============================================================
if __name__ == '__main__':
    print("=" * 50)
    print("Promise v3.2 · 2021年1-6月 日线模拟")
    print("=" * 50)

    print("\n[1] 加载数据...")
    etf_data_all = load_all()

    print("\n[2] 运行模拟...")
    result = run_simulation(etf_data_all)

    print("\n[3] 计算基准...")
    bench_nav = calc_benchmark(etf_data_all)

    print("\n[4] 生成报告...")
    write_report(result, bench_nav, etf_data_all)
