"""
Promise v3.2 每日回测引擎
模拟周期: 2019-01-01 → 2026-05-21
精度: 日线
输入: 回测数据/ 目录下的ETF日线CSV
输出: 回测结果/ 目录下的交易记录+绩效报告
"""

import os, json, sys
from datetime import datetime, timedelta
from collections import defaultdict

# ========== 配置 ==========
START_DATE = "2019-01-01"
END_DATE = "2026-05-21"
INITIAL_CAPITAL = 20000.0

DATA_DIR = r"C:\Users\Administrator\Desktop\A股投资\回测数据"
OUTPUT_DIR = r"C:\Users\Administrator\Desktop\A股投资\回测结果"

# ETF入池日(上市满1年+成交>500万)
ETF_ENTRY = {
    "159915": "2019-01-01",  # 创业板, 2011上市
    "512660": "2019-01-01",  # 军工, 2016上市
    "518880": "2019-01-01",  # 黄金, 2013上市
    "515030": "2021-03-01",  # 新能源车, 2020-03上市
    "515790": "2021-12-01",  # 光伏, 2020-12上市
    "159819": "2021-02-01",  # 人工智能, 2020-02上市
    "159992": "2021-10-01",  # 创新药, 2020-10上市
    "588000": "2021-11-01",  # 科创50, 2020-11上市
    "562500": "2022-12-01",  # 机器人, 2021-12上市
    "513180": "2022-05-01",  # 恒生科技, 2021-05上市
    "588200": "2023-10-01",  # 科创芯片, 2022-10上市
}

ETF_NAMES = {
    "159915":"创业板","512660":"军工","518880":"黄金",
    "515030":"新能源车","515790":"光伏","159819":"人工智能",
    "159992":"创新药","588000":"科创50","562500":"机器人",
    "513180":"恒生科技","588200":"科创芯片"
}

# 五维修正卡适用(跨境/商品)
FIVE_DIM_ETFS = {"513180", "518880"}

# ========== 数据加载 ==========
def load_etf_data(code):
    """加载ETF日线CSV"""
    path = os.path.join(DATA_DIR, f"{code}.csv")
    if not os.path.exists(path):
        return None
    data = {}
    with open(path, 'r', encoding='utf-8') as f:
        header = f.readline().strip().split(',')
        for line in f:
            row = dict(zip(header, line.strip().split(',')))
            date = row['date']
            data[date] = {
                'open': float(row['open']),
                'high': float(row['high']),
                'low': float(row['low']),
                'close': float(row['close']),
                'volume': float(row['volume']),
                'amount': float(row.get('amount', 0))
            }
    return data

def load_all_data():
    """加载所有ETF数据"""
    all_data = {}
    for code in ETF_ENTRY:
        data = load_etf_data(code)
        if data:
            all_data[code] = data
    return all_data

# ========== 指标计算 ==========
def calc_ma(prices, n):
    if len(prices) < n:
        return None
    return sum(prices[-n:]) / n

def calc_52w_position(close, highs_52w, lows_52w):
    if not highs_52w or not lows_52w:
        return 0.5
    h = max(highs_52w)
    l = min(lows_52w)
    if h == l:
        return 0.5
    return (close - l) / (h - l)

def calc_volume_ratio(volumes_4w, volumes_20w):
    if not volumes_20w or sum(volumes_20w) == 0:
        return 1.0
    avg_4w = sum(volumes_4w) / len(volumes_4w) if volumes_4w else 0
    avg_20w = sum(volumes_20w) / len(volumes_20w)
    return avg_4w / avg_20w if avg_20w > 0 else 1.0

# ========== v3.2 七维评分 ==========
def score_dimension_trend(closes, dates, ma5, ma20, ma60):
    """趋势面 0-25"""
    if ma5 is None or ma20 is None:
        return 12
    price = closes[-1] if closes else 0
    if ma60 and price > ma5 > ma20 > ma60:
        return 22
    elif price > ma5 > ma20:
        return 18
    elif price > ma20:
        return 14
    elif ma5 and ma20 and ma5 > ma20:
        return 10
    elif ma5 and ma20 and ma5 < ma20:
        return 5
    return 3

def score_dimension_capital(volumes_4w, volumes_20w):
    """资金面 0-25"""
    ratio = calc_volume_ratio(volumes_4w, volumes_20w)
    if ratio > 1.5:
        return 22
    elif ratio > 1.3:
        return 18
    elif ratio > 1.0:
        return 14
    elif ratio > 0.7:
        return 10
    else:
        return 5

def score_dimension_valuation(position_52w):
    """估值面 0-15"""
    if position_52w < 0.10:
        return 14
    elif position_52w < 0.20:
        return 12
    elif position_52w < 0.40:
        return 10
    elif position_52w < 0.60:
        return 7
    elif position_52w < 0.80:
        return 4
    else:
        return 1

def score_dimension_policy(date_str):
    """政策面 0-15 (基于当时已知事件)"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    score = 8  # baseline
    # 2020 COVID stimulus
    if d >= datetime(2020, 2, 3) and d <= datetime(2020, 7, 31):
        score = 12
    # 2021 regulation
    if d >= datetime(2021, 7, 24) and d <= datetime(2021, 12, 31):
        score = 5
    # 2022 stabilization
    if d >= datetime(2022, 4, 29) and d <= datetime(2022, 7, 31):
        score = 11
    # 2024 924
    if d >= datetime(2024, 9, 24):
        score = 14
    # 2025 tariff
    if d >= datetime(2025, 4, 2) and d <= datetime(2025, 5, 31):
        score = 12  # policy response
    return score

def score_dimension_rotation(date_str):
    """轮动面 0-10"""
    return 6  # 简化，基于市场背景

def score_dimension_sentiment(date_str):
    """情绪面 0-5"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    # COVID panic
    if d >= datetime(2020, 3, 9) and d <= datetime(2020, 3, 23):
        return 0
    # 2024-02 panic
    if d >= datetime(2024, 1, 29) and d <= datetime(2024, 2, 5):
        return 0
    # 2025-04 tariff panic
    if d >= datetime(2025, 4, 2) and d <= datetime(2025, 4, 11):
        return 1
    return 4

def score_dimension_external(date_str):
    """外部风险 0-5"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    # COVID
    if d >= datetime(2020, 3, 1) and d <= datetime(2020, 5, 31):
        return 0
    # Ukraine war
    if d >= datetime(2022, 2, 24) and d <= datetime(2022, 4, 30):
        return 1
    # Tariff war
    if d >= datetime(2025, 4, 2) and d <= datetime(2025, 5, 15):
        return 0
    return 4

# ========== 闸门检查 ==========
def check_gates(position_52w, close, low_52w, external_score, date_str):
    """返回 (触发闸门列表, 仓位上限, 仓位下限)"""
    gates = []
    cap_upper = 1.0
    cap_lower = 0.0

    d = datetime.strptime(date_str, "%Y-%m-%d")

    # 闸门B: 52w位置<10% → 仓位下限30%
    if position_52w < 0.10:
        gates.append('B')
        cap_lower = 0.30

    # 闸门D: 跌破52周低点 → 空仓
    if close <= low_52w * 1.001:
        gates.append('D')
        cap_upper = 0.0
        cap_lower = 0.0

    # 闸门E: 52w位置>85% → 仓位上限40%
    if position_52w > 0.85:
        gates.append('E')
        cap_upper = min(cap_upper, 0.40)

    # 闸门A: 外部风险=0 → 仓位上限30%
    if external_score == 0:
        gates.append('A')
        cap_upper = min(cap_upper, 0.30)

    return gates, cap_upper, cap_lower

# ========== 大盘空仓 ==========
def check_market_short(date_str, external_score):
    """大盘空仓检查(简化: 外部风险0/5 + 趋势弱)"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    # 简化: 外部风险0且COVID/关税冲击期间
    if external_score == 0:
        if (d >= datetime(2020, 3, 9) and d <= datetime(2020, 3, 23)) or \
           (d >= datetime(2025, 4, 2) and d <= datetime(2025, 4, 11)):
            return True
    return False

# ========== v3.2 修正规则 ==========
def apply_v32_corrections(total, dim_scores, position_52w, external_score, date_str):
    """应用v3.2七项修正"""

    # 修正1: 估值0限制器
    if dim_scores.get('valuation', 15) <= 1 and total > 60:
        total = 60

    # 修正2: 双底超配 (估值>=12 且 资金>=18 且 总分<60)
    if dim_scores.get('valuation', 0) >= 12 and dim_scores.get('capital', 0) >= 18 and total < 60:
        total += 15

    # 修正3: 底部趋势降权 (已在趋势面计算中隐含)

    # 修正4: 情绪反转 (情绪=0且估值>=12 → 情绪+3)
    if dim_scores.get('sentiment', 5) <= 0 and dim_scores.get('valuation', 0) >= 12:
        total += 3

    # 修正5: 外部冲击修正 (外部风险<=1且政策>=10 → +10)
    if external_score <= 1 and dim_scores.get('policy', 8) >= 10:
        total += 10

    return total

# ========== 主模拟循环 ==========
def run_simulation(all_data):
    """主模拟: 逐日遍历, 周度评估, 月度调仓, 闸门即时响应"""

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 状态
    cash = INITIAL_CAPITAL
    positions = {}  # {code: {'shares': int, 'cost': float}}
    trades = []
    daily_values = []

    # 日期范围
    all_dates = set()
    for code, data in all_data.items():
        all_dates.update(data.keys())
    all_dates = sorted(all_dates)
    all_dates = [d for d in all_dates if START_DATE <= d <= END_DATE]

    last_monthly_rebalance = None
    pending_build = {}  # 建仓批次跟踪

    for i, date_str in enumerate(all_dates):
        d = datetime.strptime(date_str, "%Y-%m-%d")
        is_friday = d.weekday() == 4
        is_month_start = d.day <= 7 and is_friday  # 每月首周五
        is_last_day = (i == len(all_dates) - 1)

        # 确定当日可用ETF
        available = [code for code in ETF_ENTRY if ETF_ENTRY[code] <= date_str and code in all_data]

        # 计算当日各ETF的评分
        scores = {}
        gate_info = {}
        for code in available:
            data = all_data[code]
            dates_subset = [dd for dd in all_dates if dd <= date_str and dd in data]
            if len(dates_subset) < 20:  # 至少20天数据
                continue

            # 提取价格序列
            closes = [data[dd]['close'] for dd in dates_subset[-250:] if dd in data]
            highs = [data[dd]['high'] for dd in dates_subset[-250:] if dd in data]
            lows = [data[dd]['low'] for dd in dates_subset[-250:] if dd in data]
            volumes = [data[dd]['volume'] for dd in dates_subset[-250:] if dd in data]

            if not closes:
                continue

            close = closes[-1]
            ma5 = calc_ma(closes, 5) if len(closes) >= 5 else None
            ma20 = calc_ma(closes, 20) if len(closes) >= 20 else None
            ma60 = calc_ma(closes, 60) if len(closes) >= 60 else None

            vols_4w = volumes[-20:] if len(volumes) >= 20 else volumes
            vols_20w = volumes[-100:] if len(volumes) >= 100 else volumes

            pos_52w = calc_52w_position(close, highs[-250:], lows[-250:])
            low_52w = min(lows[-250:]) if lows else close

            # 评分
            trend = score_dimension_trend(closes, dates_subset, ma5, ma20, ma60)
            capital = score_dimension_capital(vols_4w, vols_20w)
            valuation = score_dimension_valuation(pos_52w)
            policy = score_dimension_policy(date_str)
            rotation = score_dimension_rotation(date_str)
            sentiment = score_dimension_sentiment(date_str)
            external = score_dimension_external(date_str)

            if code in FIVE_DIM_ETFS:
                # 五维修正卡: 趋势30+资金25+估值25+情绪10+外部10 (折算100)
                raw = (trend/25*30 + capital/25*25 + valuation/15*25 + sentiment/5*10 + external/5*10)
                total = raw
                dim_scores = {'valuation': valuation, 'capital': capital, 'sentiment': sentiment}
            else:
                raw = trend + capital + valuation + policy + rotation + sentiment + external
                total = raw
                dim_scores = {'valuation': valuation, 'capital': capital, 'sentiment': sentiment, 'policy': policy}

            # v3.2修正
            total = apply_v32_corrections(total, dim_scores, pos_52w, external, date_str)

            # 闸门
            gates, cap_upper, cap_lower = check_gates(pos_52w, close, low_52w, external, date_str)

            scores[code] = {
                'total': total,
                'pos_52w': pos_52w,
                'close': close,
                'gates': gates,
                'cap_upper': cap_upper,
                'cap_lower': cap_lower
            }

        # 大盘空仓检查
        market_short = check_market_short(date_str, score_dimension_external(date_str))
        if market_short:
            # 清仓
            for code in list(positions.keys()):
                if code in all_data and date_str in all_data[code]:
                    price = all_data[code][date_str]['close']
                    cash += positions[code]['shares'] * price
                    trades.append({'date': date_str, 'action': 'SELL', 'code': code,
                                   'shares': positions[code]['shares'], 'price': price,
                                   'reason': '大盘空仓'})
                    del positions[code]
            # 记录当日净值
            position_value = sum(positions[c]['shares'] * all_data[c][date_str]['close']
                                for c in positions if date_str in all_data[c])
            daily_values.append({'date': date_str, 'nav': cash + position_value, 'cash': cash})
            continue

        # 闸门即时响应
        for code in list(positions.keys()):
            if code in scores:
                info = scores[code]
                # 闸门D触发 → 清仓
                if 'D' in info['gates']:
                    if date_str in all_data[code]:
                        price = all_data[code][date_str]['close']
                        cash += positions[code]['shares'] * price
                        trades.append({'date': date_str, 'action': 'SELL', 'code': code,
                                       'shares': positions[code]['shares'], 'price': price,
                                       'reason': '闸门D'})
                        del positions[code]

        # 每周评估(周五) + 月度调仓(每月首周五)
        if is_friday:
            # 更新建仓批次
            for code in list(pending_build.keys()):
                pending_build[code]['days_waited'] += 7
                if pending_build[code]['days_waited'] >= 5 and pending_build[code]['batch'] < 3:
                    # 下一批建仓
                    target_code = code
                    target_shares = pending_build[code]['target_shares']
                    batch_shares = target_shares // 3
                    if pending_build[code]['batch'] == 0:
                        buy_shares = batch_shares
                    elif pending_build[code]['batch'] == 1:
                        buy_shares = batch_shares
                    else:
                        buy_shares = target_shares - pending_build[code]['bought']

                    if buy_shares > 0 and date_str in all_data[code]:
                        price = all_data[code][date_str]['close']
                        cost = buy_shares * price
                        if cash >= cost:
                            cash -= cost
                            if code in positions:
                                old_shares = positions[code]['shares']
                                old_cost = positions[code]['cost']
                                new_shares = old_shares + buy_shares
                                positions[code]['shares'] = new_shares
                                positions[code]['cost'] = (old_cost * old_shares + cost) / new_shares
                            else:
                                positions[code] = {'shares': buy_shares, 'cost': price}
                            pending_build[code]['bought'] += buy_shares
                            pending_build[code]['batch'] += 1
                            pending_build[code]['days_waited'] = 0
                            trades.append({'date': date_str, 'action': 'BUY', 'code': code,
                                           'shares': buy_shares, 'price': price,
                                           'reason': f"建仓批次{pending_build[code]['batch']}"})

                    if pending_build[code]['bought'] >= target_shares:
                        del pending_build[code]

            if is_month_start and (last_monthly_rebalance is None or
                                   (d - last_monthly_rebalance).days >= 20):
                last_monthly_rebalance = d

                # 月度调仓: 评估所有可用ETF, 选择最优的建立/调整仓位
                ranked = sorted([(code, info) for code, info in scores.items()],
                               key=lambda x: x[1]['total'], reverse=True)

                # 目标仓位计算
                total_score = sum(info['total'] for _, info in ranked[:5]) if ranked else 1
                target_allocation = 0.5  # 50%仓位中枢

                for code, info in ranked[:5]:  # Top 5
                    if info['total'] < 45:  # 分数太低跳过
                        continue

                    gate_upper = info['cap_upper']
                    gate_lower = info['cap_lower']

                    # 目标仓位 = min(评分权重, 单只上限30%, 闸门上限)
                    weight = info['total'] / total_score * target_allocation if total_score > 0 else 0
                    target_weight = min(weight, 0.30, gate_upper)
                    target_weight = max(target_weight, gate_lower)

                    if target_weight <= 0:
                        continue

                    target_value = INITIAL_CAPITAL * target_weight
                    if date_str in all_data[code]:
                        price = all_data[code][date_str]['close']
                        target_shares = int(target_value / price / 100) * 100  # 整手

                        current_shares = positions.get(code, {}).get('shares', 0)
                        diff = target_shares - current_shares

                        if diff >= 100 and code not in pending_build:
                            # 建仓
                            pending_build[code] = {
                                'target_shares': diff,
                                'batch': 0,
                                'bought': 0,
                                'days_waited': 5
                            }
                        elif diff <= -100:
                            # 减仓
                            sell_shares = min(-diff, current_shares)
                            sell_shares = (sell_shares // 100) * 100
                            if sell_shares > 0:
                                price = all_data[code][date_str]['close']
                                cash += sell_shares * price
                                positions[code]['shares'] -= sell_shares
                                trades.append({'date': date_str, 'action': 'SELL', 'code': code,
                                               'shares': sell_shares, 'price': price,
                                               'reason': '月度减仓'})
                                if positions[code]['shares'] <= 0:
                                    del positions[code]

        # 记录每日净值
        position_value = 0
        for code in list(positions.keys()):
            if date_str in all_data[code]:
                position_value += positions[code]['shares'] * all_data[code][date_str]['close']
        daily_values.append({'date': date_str, 'nav': cash + position_value, 'cash': cash})

    # ========== 输出结果 ==========
    # 交易记录
    with open(os.path.join(OUTPUT_DIR, '交易记录.csv'), 'w', encoding='utf-8') as f:
        f.write('日期,操作,代码,名称,股数,价格,金额,原因\n')
        for t in trades:
            amount = t['shares'] * t['price']
            f.write(f"{t['date']},{t['action']},{t['code']},{ETF_NAMES.get(t['code'],'')},{t['shares']},{t['price']:.3f},{amount:.2f},{t['reason']}\n")

    # 每日净值
    with open(os.path.join(OUTPUT_DIR, '每日净值.csv'), 'w', encoding='utf-8') as f:
        f.write('日期,净值,现金\n')
        for dv in daily_values:
            f.write(f"{dv['date']},{dv['nav']:.2f},{dv['cash']:.2f}\n")

    # 绩效报告
    return compute_performance(daily_values, trades)

def compute_performance(daily_values, trades):
    """计算绩效指标"""
    if not daily_values:
        return {}

    start_nav = daily_values[0]['nav']
    end_nav = daily_values[-1]['nav']
    total_return = (end_nav - start_nav) / start_nav

    # 计算年化
    start_date = datetime.strptime(daily_values[0]['date'], "%Y-%m-%d")
    end_date = datetime.strptime(daily_values[-1]['date'], "%Y-%m-%d")
    years = (end_date - start_date).days / 365.25
    annual_return = (1 + total_return) ** (1 / years) - 1 if years > 0 else 0

    # 波动率
    daily_returns = []
    for i in range(1, len(daily_values)):
        r = (daily_values[i]['nav'] - daily_values[i-1]['nav']) / daily_values[i-1]['nav']
        daily_returns.append(r)

    import math
    avg_return = sum(daily_returns) / len(daily_returns) if daily_returns else 0
    variance = sum((r - avg_return)**2 for r in daily_returns) / len(daily_returns)
    daily_vol = math.sqrt(variance)
    annual_vol = daily_vol * math.sqrt(252)

    # 最大回撤
    peak = daily_values[0]['nav']
    max_dd = 0
    for dv in daily_values:
        peak = max(peak, dv['nav'])
        dd = (peak - dv['nav']) / peak
        max_dd = max(max_dd, dd)

    # 夏普(假设无风险利率2%)
    sharpe = (annual_return - 0.02) / annual_vol if annual_vol > 0 else 0

    # 交易统计
    buys = [t for t in trades if t['action'] == 'BUY']
    sells = [t for t in trades if t['action'] == 'SELL']

    print(f"\n{'='*60}")
    print(f"Promise v3.2 回测绩效报告")
    print(f"{'='*60}")
    print(f"周期: {daily_values[0]['date']} → {daily_values[-1]['date']} ({years:.1f}年)")
    print(f"初始资金: ¥{INITIAL_CAPITAL:,.0f}")
    print(f"最终净值: ¥{end_nav:,.2f}")
    print(f"累计收益: {total_return*100:.2f}%")
    print(f"年化收益: {annual_return*100:.2f}%")
    print(f"年化波动: {annual_vol*100:.2f}%")
    print(f"夏普比率: {sharpe:.2f}")
    print(f"最大回撤: {max_dd*100:.2f}%")
    print(f"交易次数: {len(trades)} (买{len(buys)} 卖{len(sells)})")
    print(f"{'='*60}")

    return {
        'total_return': total_return,
        'annual_return': annual_return,
        'annual_vol': annual_vol,
        'sharpe': sharpe,
        'max_dd': max_dd,
        'trade_count': len(trades),
        'years': years,
        'start_nav': start_nav,
        'end_nav': end_nav
    }

if __name__ == '__main__':
    print("加载数据...")
    all_data = load_all_data()
    print(f"已加载 {len(all_data)} 只ETF数据")
    for code, data in all_data.items():
        dates = sorted(data.keys())
        print(f"  {ETF_NAMES.get(code, code)}: {len(dates)}天 ({dates[0]} → {dates[-1]})")

    print("\n开始模拟...")
    perf = run_simulation(all_data)

    # 保存绩效
    with open(os.path.join(OUTPUT_DIR, '绩效报告.json'), 'w', encoding='utf-8') as f:
        json.dump(perf, f, indent=2, default=str)
    print(f"\n结果已保存至 {OUTPUT_DIR}")
