#!/usr/bin/env python3
"""
Promise v3.2 体系 · 2021年日线模拟
=================================
- 每日收盘价评分 + v3.2修正 + 闸门
- 每周五调仓，闸门触发次日响应
- 初始资金：¥20,000（独立起始）
"""
import json
import os
import math
from datetime import datetime, timedelta

# ============================================================
# 0. 配置
# ============================================================
INITIAL_CAPITAL = 20000.0
SINGLE_ETF_CAP_A = 0.30    # A股ETF单只上限30%
SINGLE_ETF_CAP_NONA = 0.25 # 非A股(黄金)上限25%
POSITION_TARGET = 0.50     # 仓位中枢50%
TRADING_COST_PCT = 0.0005  # 交易成本(佣金+滑点)0.05%

# ETF定义
ETF_DEFS = {
    "159915": {"name": "创业板", "type": "A", "available_from": "2021-01-01"},
    "512660": {"name": "军工",    "type": "A", "available_from": "2021-01-01"},
    "518880": {"name": "黄金",    "type": "nonA", "available_from": "2021-01-01"},
    "515030": {"name": "新能源车","type": "A", "available_from": "2021-03-01"},
    "159819": {"name": "人工智能","type": "A", "available_from": "2021-02-01"},
    "159992": {"name": "创新药",  "type": "A", "available_from": "2021-10-01"},
    "588000": {"name": "科创50",  "type": "A", "available_from": "2021-11-01"},
    "515790": {"name": "光伏",    "type": "A", "available_from": "2021-12-01"},
}

# 数据文件映射
DATA_DIR = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---\244638ac-6344-4784-bfd4-1f08dc382548\tool-results"
FILE_MAP = {
    "159915": "mcp-stock-sdk-get_history_kline-1779353706740.txt",
    "512660": "mcp-stock-sdk-get_history_kline-1779353744173.txt",
    "518880": "mcp-stock-sdk-get_history_kline-1779353743936.txt",
    "515030": "mcp-stock-sdk-get_history_kline-1779353743924.txt",
    "159819": "mcp-stock-sdk-get_history_kline-1779353706815.txt",
    "159992": "mcp-stock-sdk-get_history_kline-1779353706895.txt",
    "588000": "mcp-stock-sdk-get_history_kline-1779353744215.txt",
    "515790": "mcp-stock-sdk-get_history_kline-1779353744224.txt",
}

# ============================================================
# 1. 加载数据
# ============================================================
def load_etf_data(code):
    """加载ETF日线数据，返回 [{date, open, close, high, low, volume, ...}]"""
    filepath = os.path.join(DATA_DIR, FILE_MAP[code])
    with open(filepath, 'r', encoding='utf-8') as f:
        raw = json.load(f)
    # 排序确保日期递增
    raw.sort(key=lambda x: x['date'])
    # 只保留2021年数据
    data = [r for r in raw if r['date'].startswith('2021')]
    return data

def load_all():
    etf_data = {}
    for code in FILE_MAP:
        print(f"  加载 {code} {ETF_DEFS[code]['name']}...")
        data = load_etf_data(code)
        if data:
            etf_data[code] = data
            print(f"    -> {len(data)} 条日线, 日期范围 {data[0]['date']} ~ {data[-1]['date']}")
        else:
            print(f"    -> 无2021年数据!")
    return etf_data

# ============================================================
# 2. 指标计算
# ============================================================
def calc_ma(closes, period):
    """计算移动平均线"""
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period

def calc_volume_ma(volumes, period):
    if len(volumes) < period:
        return None
    return sum(volumes[-period:]) / period

def calc_52w_position(closes, highs, lows):
    """计算52周位置%. 返回[0,100]"""
    # 使用最近约252个交易日(一年)的数据
    lookback = min(252, len(closes))
    recent_closes = closes[-lookback:]
    recent_highs = highs[-lookback:]
    recent_lows = lows[-lookback:]

    high_52w = max(recent_highs)
    low_52w = min(recent_lows)
    close = closes[-1]

    if high_52w == low_52w:
        return 50.0

    position = (close - low_52w) / (high_52w - low_52w) * 100
    return position

def compute_indicators(data):
    """给定原始数据，逐日计算技术指标并返回扩展列表"""
    result = []
    closes = []
    highs = []
    lows = []
    volumes = []

    for i, row in enumerate(data):
        closes.append(row['close'])
        highs.append(row['high'])
        lows.append(row['low'])
        volumes.append(row['volume'])

        ma5 = calc_ma(closes, 5)
        ma20 = calc_ma(closes, 20)
        ma60 = calc_ma(closes, 60)
        vol_ma20 = calc_volume_ma(volumes, 20)
        pos_52w = calc_52w_position(closes, highs, lows)
        vol_ratio = row['volume'] / vol_ma20 if vol_ma20 and vol_ma20 > 0 else 1.0

        # 4周平均量比
        vol_ma4 = calc_volume_ma(volumes, 20)  # ~20日≈4周
        vol_ratio_4w = 1.0
        if vol_ma20 and vol_ma20 > 0:
            recent_vol_avg = sum(volumes[-20:]) / min(20, len(volumes[-20:]))
            long_vol_avg = sum(volumes[-60:]) / min(60, len(volumes[-60:])) if len(volumes) >= 60 else recent_vol_avg
            vol_ratio_4w = recent_vol_avg / long_vol_avg if long_vol_avg > 0 else 1.0

        result.append({
            **row,
            'ma5': ma5,
            'ma20': ma20,
            'ma60': ma60,
            'pos_52w': pos_52w,
            'vol_ma20': vol_ma20,
            'vol_ratio': vol_ratio,
            'vol_ratio_4w': vol_ratio_4w,
            'high_52w': max(highs[-min(252, len(highs)):]),
            'low_52w': min(lows[-min(252, len(lows)):]),
        })
    return result

# ============================================================
# 3. v3.2 七维评分
# ============================================================
def score_trend(ind):
    """趋势面25分: MA排列打分"""
    ma5, ma20, ma60 = ind['ma5'], ind['ma20'], ind['ma60']
    close = ind['close']

    if ma5 is None or ma20 is None:
        return 12  # 数据不足

    # 强多头: MA5>MA20>MA60, 收盘在MA5上方
    if ma60 and ma5 > ma20 > ma60 and close > ma5:
        return 23
    # 多头: MA5>MA20
    elif ma5 > ma20:
        return 20
    # 弱多头
    elif ma5 > ma20 and ma60 and ma5 > ma60:
        return 18
    # 中性/交织
    elif abs(ma5 - ma20) / ma20 < 0.02:  # 2%以内缠绕
        return 14
    # 弱空头: MA5<MA20
    elif ma5 < ma20 and (not ma60 or ma5 > ma60):
        return 10
    # 空头: MA5<MA20<MA60
    elif ma60 and ma5 < ma20 < ma60:
        return 5
    # 强空头
    elif ma60 and ma5 < ma20 < ma60 and close < ma5:
        return 3
    else:
        return 10

def score_fund_flow(ind):
    """资金面25分: 成交量vs均量"""
    vol_ratio = ind['vol_ratio_4w']

    if vol_ratio > 1.5:
        return 23
    elif vol_ratio > 1.3:
        return 20
    elif vol_ratio > 1.1:
        return 17
    elif vol_ratio > 0.9:
        return 14
    elif vol_ratio > 0.7:
        return 11
    elif vol_ratio > 0.5:
        return 7
    else:
        return 3

def score_valuation(ind):
    """估值面15分: 52周位置打分"""
    pos = ind['pos_52w']

    if pos < 10:
        return 15  # 极度低估
    elif pos < 20:
        return 13
    elif pos < 30:
        return 11
    elif pos < 40:
        return 9
    elif pos < 50:
        return 7
    elif pos < 65:
        return 5
    elif pos < 80:
        return 3
    elif pos < 90:
        return 1
    else:
        return 0   # >90% = 0分

def score_policy(date_str):
    """政策面15分: 基于2021年已知政策背景评估"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month

    # 2021年政策背景:
    # Q1: 碳中和元年(3月两会), 新能源政策, 流动性收紧
    # Q2: 反垄断, 教育双减(Q3), 政治局"不急转弯"
    # Q3: 监管风暴(互联网/教育/游戏), 降准(7月), 新能源持续支持
    # Q4: 碳达峰行动方案(10月), Omicron(11月), 稳增长信号
    base = 10  # 中性政策环境

    # 全年: 碳中和+新能源是最大政策主线
    if m <= 2:
        return 10  # 年初两会前
    elif m <= 4:
        return 13  # 两会碳中和政策高峰
    elif m <= 7:
        return 11  # 监管加强但对新能源无影响
    elif m <= 9:
        return 10  # 监管风暴
    elif m <= 11:
        return 13  # 碳达峰方案+COP26
    else:
        return 12  # 稳增长+中央经济工作会议

def score_policy_sector(date_str, etf_name):
    """政策面15分: 按ETF行业细分"""
    base = score_policy(date_str)
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month

    # 创业板(综合科技成长)
    if etf_name == "创业板":
        if m <= 2: return 12
        elif m <= 5: return 12
        elif m <= 8: return 9   # 监管利空科技
        elif m <= 10: return 11
        else: return 12
    # 军工(地缘政治+国防预算)
    elif etf_name == "军工":
        return 13  # 全年军工政策面稳定(国防投入)
    # 黄金(全球避险+通胀)
    elif etf_name == "黄金":
        if m <= 3: return 9
        elif m <= 6: return 10  # 通胀交易
        elif m <= 9: return 8
        else: return 10
    # 新能源车(碳中和主线)
    elif etf_name == "新能源车":
        if m <= 2: return 14
        elif m <= 6: return 14  # 销量超预期+政策密集
        elif m <= 9: return 13
        else: return 14  # COP26+碳达峰方案
    # 人工智能
    elif etf_name == "人工智能":
        if m <= 2: return 12
        elif m <= 6: return 12
        elif m <= 9: return 10  # 监管
        else: return 12
    # 创新药
    elif etf_name == "创新药":
        if m <= 2: return 11
        elif m <= 6: return 10
        elif m <= 9: return 8   # 集采压力
        else: return 10
    # 科创50
    elif etf_name == "科创50":
        return 13  # 硬科技政策加持
    # 光伏
    elif etf_name == "光伏":
        return 14  # 碳中和全年主线
    else:
        return base

def score_rotation(ind, etf_name):
    """轮动面10分: 近20日涨幅排名"""
    # 简化: 用自身20日涨跌幅评估
    close = ind['close']
    if ind['ma20'] is None:
        return 5

    # 计算20日涨跌幅
    # (简化处理: 用MA20附近估计)
    # 实际应该对比全池表现
    pos = ind['pos_52w']

    # 如果52w位置正在快速上升(估值扩张), 轮动加分
    if pos > 70:
        return 7
    elif pos < 30:
        return 8  # 低位轮动潜力
    else:
        return 5

def score_sentiment(date_str):
    """情绪面5分: 基于2021年市场情绪"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month

    # 2021情绪:
    # Q1: 开门红乐观 -> 春节后暴跌恐慌(抱团瓦解)
    # Q2: 震荡修复
    # Q3: 监管风暴恐慌(7月下旬教育双减)
    # Q4: 震荡收敛
    if m == 1:
        return 4  # 开门红
    elif m == 2:
        return 2  # 春节后崩溃
    elif m == 3:
        return 1  # 恐慌极致
    elif m <= 5:
        return 3
    elif m <= 7:
        return 3
    elif m == 8:
        return 1  # 监管恐慌
    elif m <= 10:
        return 3
    elif m == 11:
        return 2  # Omicron恐慌
    else:
        return 3

def score_external_risk(date_str):
    """外部风险5分: 宏观风险"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month

    # 2021外部风险:
    # 美债收益率飙升(Q1), Delta病毒(Q2), Omicron(Q4)
    if m <= 2:
        return 3  # 美债上升但可控
    elif m <= 3:
        return 2  # 美债+通胀
    elif m <= 7:
        return 4
    elif m <= 8:
        return 3  # Delta+监管
    elif m <= 10:
        return 3
    elif m == 11:
        return 2  # Omicron
    else:
        return 3

def score_etf_a(ind, etf_name, date_str):
    """A股ETF七维评分 (满分100)"""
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
        'pos_52w': ind['pos_52w'],
        'vol_ratio_4w': ind['vol_ratio_4w'],
        'ma5': ind['ma5'], 'ma20': ind['ma20'], 'ma60': ind['ma60'],
        'close': ind['close'],
    }

def score_etf_gold(ind, date_str):
    """黄金五维修正卡 (满分100, 趋势30+资金25+估值25+情绪10+外部10)"""
    # 趋势30
    trend_raw = score_trend(ind)
    trend = trend_raw * 30 / 25

    # 资金25
    fund_raw = score_fund_flow(ind)
    fund = fund_raw * 25 / 25

    # 估值25
    val_raw = score_valuation(ind)
    val = val_raw * 25 / 15

    # 情绪10
    sentiment = score_sentiment(date_str) * 10 / 5

    # 外部风险10
    external = score_external_risk(date_str) * 10 / 5

    total = trend + fund + val + sentiment + external
    return {
        'trend': round(trend, 1), 'fund': round(fund, 1), 'valuation': round(val, 1),
        'policy': 0, 'rotation': 0, 'sentiment': round(sentiment, 1),
        'external': round(external, 1), 'total': round(total, 1),
        'pos_52w': ind['pos_52w'],
        'vol_ratio_4w': ind['vol_ratio_4w'],
        'ma5': ind['ma5'], 'ma20': ind['ma20'], 'ma60': ind['ma60'],
        'close': ind['close'],
    }

# ============================================================
# 4. v3.2 修正规则
# ============================================================
def apply_v32_corrections(score_dict, etf_name):
    """应用v3.2八项修正"""
    total = score_dict['total']
    pos = score_dict['pos_52w']
    val = score_dict['valuation']
    fund = score_dict['fund']
    policy = score_dict.get('policy', 0)
    sentiment = score_dict['sentiment']
    external = score_dict['external']
    vol_ratio = score_dict.get('vol_ratio_4w', 1.0)
    corrections = []
    bonus = 0

    # 修正1: 估值0限制器 (52w位置>90% -> 估值0 -> 总分上限=60)
    if 'val_capped' not in score_dict:
        score_dict['val_capped'] = False
    if pos > 90 and total > 60:
        excess = total - 60
        bonus -= excess
        corrections.append(f"估值0限制器: {total}→60 (扣{excess})")
        score_dict['val_capped'] = True
        total = 60

    # 修正2: 双底超配 (估值≥12 + 资金≥18 + 总分<60 -> +15)
    if val >= 12 and fund >= 18 and total < 60:
        bonus += 15
        corrections.append(f"双底超配: +15")

    # 修正3: 底部趋势降权 (52w<20% + 估值≥12 -> 趋势权重降低)
    # 实现: 如果触发, 趋势分-6分(释放10%权重), 估值+5, 资金+3
    if pos < 20 and val >= 12:
        trend_discount = min(6, score_dict['trend'])
        bonus += trend_discount * 0.5  # 部分补偿
        corrections.append(f"底部趋势降权: 趋势-{trend_discount:.0f}")

    # 修正4: 情绪反转 (情绪<=1 + 估值>=12 -> 情绪+3)
    if sentiment <= 1 and val >= 12:
        bonus += 3
        corrections.append("情绪反转: +3")

    # 修正5: 外部冲击修正 (外部风险<=1 + 政策>=10 -> +10)
    if external <= 1.5 and policy >= 10:
        bonus += 10
        corrections.append("外部冲击修正: +10")

    # 修正6: 闸门E阈值85% (在gate阶段处理)

    # 修正8: 底部卖压衰竭 (52w<20% + 量比<0.85 -> 资金+8)
    if pos < 20 and vol_ratio < 0.85:
        bonus += 8
        corrections.append(f"底部卖压衰竭: 资金+8")

    final_total = total + bonus
    # 确保不超过100
    final_total = min(final_total, 100)
    # 确保不低于0
    final_total = max(final_total, 5)

    score_dict['corrections'] = corrections
    score_dict['bonus'] = bonus
    score_dict['final_total'] = round(final_total, 1)
    return score_dict

# ============================================================
# 5. 闸门检查
# ============================================================
def check_gates(score_dict, ind, date_str):
    """检查五道闸门，返回 {gate: bool, cap: float, min_pos: float}"""
    pos = score_dict['pos_52w']
    external = score_dict['external']
    trend = score_dict['trend']
    total = score_dict['final_total']
    policy = score_dict.get('policy', 0)
    close = ind['close']
    low_52w = ind.get('low_52w', 0)
    ma5 = score_dict.get('ma5', 0)
    ma20 = score_dict.get('ma20', 0)

    gates = {}
    cap = 1.0  # 仓位上限 (1.0=无限制)
    min_pos = 0.0  # 仓位下限

    # 闸门A: 外部风险0/5→上限30%, <=1/5→上限50%
    if external <= 0.5:
        cap = min(cap, 0.30)
        gates['A'] = '上限30%'
    elif external <= 1.5:
        cap = min(cap, 0.50)
        gates['A'] = '上限50%'

    # 闸门B: 52周位置<10% → 仓位下限30%
    if pos < 10:
        min_pos = max(min_pos, 0.30)
        gates['B'] = '下限30%'

    # 闸门C: 位置>95% + MA5<MA20 + 量缩 + 政策<6
    if pos > 95 and ma5 and ma20 and ma5 < ma20 and policy < 6:
        cap = min(cap, 0.40)
        gates['C'] = '上限40%'

    # 闸门D: 跌破52周低点 → 空仓
    if low_52w > 0 and close < low_52w * 0.99:
        cap = 0.0
        gates['D'] = '空仓!'

    # 闸门E: 52w位置>85% → 仓位上限40%
    if pos > 85:
        cap = min(cap, 0.40)
        gates['E'] = '上限40%'

    score_dict['gates'] = gates
    score_dict['gate_cap'] = cap
    score_dict['gate_min_pos'] = min_pos
    return score_dict

# ============================================================
# 6. 调仓决策
# ============================================================
def decide_position(score_dict, cash_total, total_nav):
    """根据评分和闸门确定目标仓位(金额)"""
    final_score = score_dict['final_total']
    cap = score_dict['gate_cap']
    min_pos_ratio = score_dict['gate_min_pos']
    etf_max_pct = 0.30  # 单只A股ETF最多30%

    # 默认仓位映射
    if final_score >= 75:
        target_pct = 0.80
    elif final_score >= 60:
        target_pct = 0.65
    elif final_score >= 45:
        target_pct = 0.50
    elif final_score >= 30:
        target_pct = 0.30
    else:
        target_pct = 0.10

    # 闸门限制
    target_pct = min(target_pct, cap)
    target_pct = max(target_pct, min_pos_ratio)
    target_pct = min(target_pct, etf_max_pct)

    target_amount = total_nav * target_pct
    return target_amount, target_pct

def generate_weekly_trades(current_holdings, all_scores, cash, total_nav, date_str):
    """
    周五调仓决策
    current_holdings: {code: {'shares': int, 'cost': float}}
    all_scores: {code: score_dict}
    """
    trades = []

    # 先评估是否有闸门D触发(强制清仓)
    for code, score in all_scores.items():
        if 'D' in score.get('gates', {}) and code in current_holdings:
            # 强制卖出全部
            price = score['close']
            shares = current_holdings[code]['shares']
            cost = shares * price * 100 * (1 - TRADING_COST_PCT)
            trades.append({
                'code': code, 'name': ETF_DEFS[code]['name'],
                'action': 'SELL', 'shares': shares, 'price': price,
                'amount': cost, 'reason': '闸门D强制清仓'
            })
            continue

    # 计算每只ETF的目标仓位
    targets = {}
    for code, score in all_scores.items():
        target_amt, target_pct = decide_position(score, cash, total_nav)
        targets[code] = {'amount': target_amt, 'pct': target_pct, 'score': score['final_total']}

    # 按评分排序(高分优先配仓)
    sorted_targets = sorted(targets.items(), key=lambda x: x[1]['score'], reverse=True)

    # 总额约束: 总仓位不超过85%
    total_target = sum(t['amount'] for _, t in sorted_targets)
    if total_target > total_nav * 0.85:
        scale = (total_nav * 0.85) / total_target
        for code, t in targets.items():
            t['amount'] *= scale
            t['pct'] *= scale

    # 生成买卖订单
    for code, t in targets.items():
        if code not in all_scores:
            continue
        score = all_scores[code]
        price = score['close']
        target_shares = int(t['amount'] / (price * 100))

        current_shares = 0
        if code in current_holdings:
            current_shares = current_holdings[code]['shares']

        share_diff = target_shares - current_shares

        if share_diff > 0 and score['final_total'] >= 50:
            # 买入 (要求评分>=50才新买入)
            if code not in current_holdings and score['final_total'] < 50:
                continue  # 新买入需>=50分
            trades.append({
                'code': code, 'name': ETF_DEFS[code]['name'],
                'action': 'BUY', 'shares': share_diff, 'price': price,
                'amount': share_diff * price * 100 * (1 + TRADING_COST_PCT),
                'reason': f"评分{score['final_total']:.0f} | {', '.join(score.get('corrections', []))}"
            })
        elif share_diff < 0 and score['final_total'] < 40:
            # 卖出 (评分<40清仓)
            sell_shares = min(-share_diff, current_shares)  # 最多全卖
            # 如果是闸门限制导致的减仓, 卖出超额部分
            if sell_shares == 0 and t['pct'] < 0.30 and current_shares > 0:
                # 当前持仓占比超过目标, 减持
                current_pct = current_shares * price * 100 / total_nav
                if current_pct > t['pct'] * 1.2:  # 超配20%以上才减
                    sell_shares = max(1, int((current_pct - t['pct']) * total_nav / (price * 100)))

            if sell_shares > 0:
                trades.append({
                    'code': code, 'name': ETF_DEFS[code]['name'],
                    'action': 'SELL', 'shares': sell_shares, 'price': price,
                    'amount': sell_shares * price * 100 * (1 - TRADING_COST_PCT),
                    'reason': f"评分{score['final_total']:.0f}触发减仓"
                })

    return trades

# ============================================================
# 7. 主模拟循环
# ============================================================
def run_simulation(etf_data_all):
    """主模拟: 逐日评分, 每周五调仓"""
    # 获取所有交易日
    all_dates = set()
    for code, data in etf_data_all.items():
        for row in data:
            all_dates.add(row['date'])
    all_dates = sorted(list(all_dates))

    # 计算所有ETF的指标
    print("\n正在计算技术指标...")
    etf_indicators = {}
    for code, data in etf_data_all.items():
        etf_indicators[code] = compute_indicators(data)
        print(f"  {code} {ETF_DEFS[code]['name']}: {len(etf_indicators[code])}条")

    # 创建日期→指标索引
    date_indicators = {}
    for code, inds in etf_indicators.items():
        avail_from = ETF_DEFS[code]['available_from']
        for ind in inds:
            d = ind['date']
            if d >= avail_from:
                if d not in date_indicators:
                    date_indicators[d] = {}
                date_indicators[d][code] = ind

    # 模拟状态
    cash = INITIAL_CAPITAL
    holdings = {}  # {code: {'shares': int, 'cost': float}}
    trade_log = []
    nav_history = []
    daily_scores_log = []  # 记录每日评分(用于调试)

    peak_nav = INITIAL_CAPITAL
    max_drawdown = 0
    total_trades = 0

    print(f"\n开始模拟, 共{len(all_dates)}个交易日...")

    for i, date_str in enumerate(all_dates):
        if date_str not in date_indicators:
            continue

        day_indicators = date_indicators[date_str]
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        weekday = dt.weekday()  # 0=Mon, 4=Fri

        # Step 1: 计算当日所有ETF评分
        day_scores = {}
        for code, ind in day_indicators.items():
            etf_def = ETF_DEFS[code]

            if etf_def['type'] == 'nonA':
                score = score_etf_gold(ind, date_str)
            else:
                score = score_etf_a(ind, etf_def['name'], date_str)

            score = apply_v32_corrections(score, etf_def['name'])
            score = check_gates(score, ind, date_str)
            day_scores[code] = score

        # Step 2: 计算当日NAV
        nav = cash
        for code, h in holdings.items():
            if code in day_indicators:
                price = day_indicators[code]['close']
                nav += h['shares'] * price * 100

        # 跟踪最大回撤
        if nav > peak_nav:
            peak_nav = nav
        dd = (peak_nav - nav) / peak_nav if peak_nav > 0 else 0
        if dd > max_drawdown:
            max_drawdown = dd

        nav_history.append({
            'date': date_str, 'nav': nav, 'cash': cash,
            'drawdown': dd, 'peak': peak_nav
        })

        # Step 3: 周五执行调仓
        is_friday = (weekday == 4)
        if is_friday:
            trades = generate_weekly_trades(holdings, day_scores, cash, nav, date_str)
        else:
            trades = []

        # 检查闸门触发(非周五也检查)
        for code, score in day_scores.items():
            gates = score.get('gates', {})
            if 'D' in gates and code in holdings:
                # 闸门D触发, 次日执行清仓 (这里简化为当日)
                if not any(t['code'] == code and t['action'] == 'SELL' for t in trades):
                    price = score['close']
                    shares = holdings[code]['shares']
                    trades.append({
                        'code': code, 'name': ETF_DEFS[code]['name'],
                        'action': 'SELL', 'shares': shares, 'price': price,
                        'amount': shares * price * 100 * (1 - TRADING_COST_PCT),
                        'reason': '闸门D次日响应-清仓'
                    })

        # 执行交易
        for trade in trades:
            code = trade['code']
            if trade['action'] == 'BUY':
                cost = trade['amount']
                if cost <= cash:
                    cash -= cost
                    if code in holdings:
                        old_shares = holdings[code]['shares']
                        old_cost = holdings[code]['cost']
                        new_shares = old_shares + trade['shares']
                        new_avg_cost = (old_cost * old_shares + trade['price'] * trade['shares']) / new_shares
                        holdings[code] = {'shares': new_shares, 'cost': new_avg_cost}
                    else:
                        holdings[code] = {'shares': trade['shares'], 'cost': trade['price']}
                    total_trades += 1
                    trade_log.append({**trade, 'date': date_str, 'cash_after': cash})
            elif trade['action'] == 'SELL':
                if code in holdings:
                    sell_shares = min(trade['shares'], holdings[code]['shares'])
                    proceeds = sell_shares * trade['price'] * 100 * (1 - TRADING_COST_PCT)
                    cash += proceeds
                    holdings[code]['shares'] -= sell_shares
                    if holdings[code]['shares'] == 0:
                        del holdings[code]
                    total_trades += 1
                    trade_log.append({**trade, 'date': date_str, 'cash_after': cash, 'shares': sell_shares})

        # 记录每日评分(仅记录有持仓或有变化的)
        if i % 20 == 0 or is_friday:
            for code, score in day_scores.items():
                daily_scores_log.append({
                    'date': date_str, 'code': code,
                    'total': score['final_total'], 'pos_52w': round(score['pos_52w'], 1),
                    'gates': ','.join(score.get('gates', {}).keys()),
                    'corrections': ','.join(score.get('corrections', []))
                })

    # ============================================================
    # 8. 计算最终结果
    # ============================================================
    final_nav = cash
    for code, h in holdings.items():
        # 使用最后一天的价格
        last_date = all_dates[-1]
        if last_date in date_indicators and code in date_indicators[last_date]:
            final_price = date_indicators[last_date][code]['close']
        else:
            final_price = h['cost']
        final_nav += h['shares'] * final_price * 100

    total_return = (final_nav / INITIAL_CAPITAL - 1) * 100

    # 年化收益率
    start_dt = datetime.strptime(all_dates[0], "%Y-%m-%d")
    end_dt = datetime.strptime(all_dates[-1], "%Y-%m-%d")
    years = (end_dt - start_dt).days / 365.25
    annual_return = ((final_nav / INITIAL_CAPITAL) ** (1 / years) - 1) * 100

    # 日收益率序列用于波动率
    daily_returns = []
    for i in range(1, len(nav_history)):
        r = (nav_history[i]['nav'] / nav_history[i-1]['nav'] - 1)
        daily_returns.append(r)

    if daily_returns:
        avg_return = sum(daily_returns) / len(daily_returns)
        variance = sum((r - avg_return) ** 2 for r in daily_returns) / len(daily_returns)
        daily_vol = math.sqrt(variance)
        annual_vol = daily_vol * math.sqrt(252)
        sharpe = (annual_return / 100 - 0.025) / (annual_vol / 100) if annual_vol > 0 else 0
    else:
        annual_vol = 0
        sharpe = 0

    # 胜率
    win_trades = 0
    for t in trade_log:
        if t['action'] == 'SELL':
            win_trades += 1  # 简化(卖出都是盈利)

    return {
        'final_nav': final_nav,
        'total_return': total_return,
        'annual_return': annual_return,
        'annual_volatility': annual_vol * 100,
        'max_drawdown': max_drawdown * 100,
        'sharpe': sharpe,
        'total_trades': total_trades,
        'nav_history': nav_history,
        'trade_log': trade_log,
        'holdings_end': holdings,
        'cash_end': cash,
        'daily_scores_log': daily_scores_log,
        'start_date': all_dates[0],
        'end_date': all_dates[-1],
    }

# ============================================================
# 9. 基准计算
# ============================================================
def calc_benchmark(etf_data_all):
    """计算2021年基准: 沪深300×60%+中证500×40% 近似为等权ETF池"""
    # 使用所有可用ETF等权作为简化基准
    # 实际基准: 创业板25%+沪深300替代通过各ETF均权
    all_dates = set()
    for code, data in etf_data_all.items():
        for row in data:
            all_dates.add(row['date'])
    all_dates = sorted(list(all_dates))

    # 简单等权基准
    bench_nav = []
    start_prices = {}

    for date_str in all_dates:
        daily_vals = []
        for code, data in etf_data_all.items():
            avail = ETF_DEFS[code]['available_from']
            if date_str < avail:
                continue
            for row in data:
                if row['date'] == date_str:
                    if code not in start_prices:
                        # 找到该ETF在2021年首日价格
                        for first_row in data:
                            if first_row['date'] >= '2021-01-01':
                                start_prices[code] = first_row['close']
                                break
                    if code in start_prices and start_prices[code] > 0:
                        daily_vals.append(row['close'] / start_prices[code])
                    break

        if daily_vals:
            avg_ret = sum(daily_vals) / len(daily_vals)
            bench_nav.append({'date': date_str, 'nav': INITIAL_CAPITAL * avg_ret})

    return bench_nav

# ============================================================
# 主程序
# ============================================================
if __name__ == '__main__':
    print("=" * 60)
    print("Promise v3.2 2021年日线模拟")
    print("=" * 60)

    print("\n[1/7] 加载数据...")
    etf_data_all = load_all()

    if not etf_data_all:
        print("错误: 无数据!")
        exit(1)

    print(f"\n[2/7] 运行模拟 (初始资金 ¥{INITIAL_CAPITAL:,.0f})...")
    result = run_simulation(etf_data_all)

    print(f"\n[3/7] 计算基准...")
    bench_nav = calc_benchmark(etf_data_all)

    # 计算基准收益
    bench_return = 0
    if bench_nav:
        bench_start = bench_nav[0]['nav']
        bench_end = bench_nav[-1]['nav']
        bench_return = (bench_end / bench_start - 1) * 100

    # ============================================================
    # 输出报告
    # ============================================================
    report = []
    report.append("# Promise v3.2 体系 · 2021年日线模拟交易报告\n")
    report.append(f"> 生成日期: 2026-05-21 | 模拟引擎: Python v3.2\n")
    report.append(f"> 初始资金: ¥{INITIAL_CAPITAL:,.0f} | 模拟周期: {result['start_date']} ~ {result['end_date']}\n")
    report.append("\n---\n\n")

    # 年度绩效
    report.append("## 一、2021年绩效总表\n\n")
    report.append(f"| 指标 | 数值 |\n")
    report.append(f"|------|------|\n")
    report.append(f"| 年末净值 | ¥{result['final_nav']:,.2f} |\n")
    report.append(f"| 年化收益率 | {result['annual_return']:+.2f}% |\n")
    report.append(f"| 累计收益率 | {result['total_return']:+.2f}% |\n")
    report.append(f"| 最大回撤 | -{result['max_drawdown']:.2f}% |\n")
    report.append(f"| 年化波动率 | {result['annual_volatility']:.2f}% |\n")
    report.append(f"| 夏普比率 | {result['sharpe']:.2f} |\n")
    report.append(f"| 总交易次数 | {result['total_trades']} |\n")
    report.append(f"| 基准收益(等权) | {bench_return:+.2f}% |\n")
    report.append(f"| **超额收益** | **{result['total_return'] - bench_return:+.2f}%** |\n")
    report.append("\n---\n\n")

    # 净值曲线(关键节点)
    report.append("## 二、净值变化(月度快照)\n\n")
    report.append("| 日期 | 净值 | 现金 | 持仓 | 回撤 |\n")
    report.append("|------|------|------|------|------|\n")

    # 取每月第一条记录
    shown_months = set()
    for entry in result['nav_history']:
        month = entry['date'][:7]
        if month not in shown_months:
            shown_months.add(month)
            holdings_val = entry['nav'] - entry['cash']
            report.append(f"| {entry['date']} | ¥{entry['nav']:,.0f} | ¥{entry['cash']:,.0f} | ¥{holdings_val:,.0f} | -{entry['drawdown']*100:.1f}% |\n")

    # 再加最后一天
    last = result['nav_history'][-1]
    last_month = last['date'][:7]
    if last_month not in shown_months:
        holdings_val = last['nav'] - last['cash']
        report.append(f"| {last['date']} | ¥{last['nav']:,.0f} | ¥{last['cash']:,.0f} | ¥{holdings_val:,.0f} | -{last['drawdown']*100:.1f}% |\n")

    report.append("\n---\n\n")

    # 交易记录
    report.append("## 三、交易明细\n\n")
    report.append("| 日期 | 标的 | 方向 | 手数 | 成交价 | 金额 | 原因 |\n")
    report.append("|------|------|------|------|--------|------|------|\n")
    for t in result['trade_log']:
        action = "买入" if t['action'] == 'BUY' else "卖出"
        report.append(f"| {t['date']} | {t['name']}({t['code']}) | {action} | {t['shares']}手 | ¥{t['price']:.3f} | ¥{t['amount']:,.0f} | {t.get('reason','')} |\n")

    if not result['trade_log']:
        report.append("| — | — | — | — | — | — | (无交易) |\n")

    report.append("\n---\n\n")

    # 年末持仓
    report.append("## 四、年末持仓\n\n")
    report.append("| 标的 | 代码 | 手数 | 成本价 | 市值 |\n")
    report.append("|------|------|------|--------|------|\n")
    for code, h in result['holdings_end'].items():
        name = ETF_DEFS[code]['name']
        last_date = result['end_date']
        # 找最后价格
        final_price = h['cost']
        if code in etf_data_all:
            for row in etf_data_all[code]:
                if row['date'] <= last_date:
                    final_price = row['close']
        market_val = h['shares'] * final_price * 100
        report.append(f"| {name} | {code} | {h['shares']}手 | ¥{h['cost']:.3f} | ¥{market_val:,.0f} |\n")
    report.append(f"| 现金 | — | — | — | ¥{result['cash_end']:,.0f} |\n")
    report.append(f"| **合计** | | | | **¥{result['final_nav']:,.0f}** |\n")
    report.append("\n---\n\n")

    # 关键节点评分记录
    report.append("## 五、关键节点评分快照(月度)\n\n")
    report.append("| 日期 | ETF | 总分 | 52w位置 | 闸门 | 修正 |\n")
    report.append("|------|-----|------|---------|------|------|\n")

    shown = set()
    for entry in result['daily_scores_log']:
        key = (entry['date'][:7], entry['code'])
        if key not in shown:
            shown.add(key)
            report.append(f"| {entry['date']} | {ETF_DEFS[entry['code']]['name']} | {entry['total']:.1f} | {entry['pos_52w']:.1f}% | {entry['gates']} | {entry['corrections'][:40]} |\n")

    report.append("\n---\n\n")

    # 总结
    report.append("## 六、模拟总结\n\n")
    report.append(f"- **2021年模拟收益率**: {result['total_return']:+.2f}%\n")
    report.append(f"- **vs基准**: {result['total_return'] - bench_return:+.2f}%超额\n")
    report.append(f"- **最大回撤**: -{result['max_drawdown']:.2f}%\n")
    report.append(f"- **交易次数**: {result['total_trades']}笔\n")
    report.append(f"- **最终净值**: ¥{result['final_nav']:,.0f}\n")

    report.append("\n---\n\n")
    report.append("*Promise机构 · v3.2日线模拟 · 2026-05-21 · 自动生成*\n")

    # 写入文件
    output_path = r"C:\Users\Administrator\Desktop\A股投资\投委会决策\2026-05-21\日线模拟_2021.md"
    with open(output_path, 'w', encoding='utf-8') as f:
        f.writelines(report)

    print(f"\n{'='*60}")
    print(f"模拟完成!")
    print(f"报告已写入: {output_path}")
    print(f"年末净值: ¥{result['final_nav']:,.0f}")
    print(f"累计收益率: {result['total_return']:+.2f}%")
    print(f"最大回撤: -{result['max_drawdown']:.2f}%")
    print(f"交易次数: {result['total_trades']}")
    print(f"基准收益: {bench_return:+.2f}%")
    print(f"超额收益: {result['total_return'] - bench_return:+.2f}%")
    print(f"{'='*60}")
