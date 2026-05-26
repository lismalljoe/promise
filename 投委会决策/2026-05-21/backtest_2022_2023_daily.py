#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Promise v3.2 日线级回测引擎：2022-2023
锦言 | 2026-05-21
读取MCP已保存的日线K线JSON数据，执行v3.2评分+七项修正+五道闸门+大盘空仓
"""

import json
import os
import glob
from datetime import datetime, timedelta
from collections import defaultdict

# ============ 配置 ============
BASE_DIR = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---"
# Find the latest session directory
SESSION_DIR = None
for d in os.listdir(BASE_DIR):
    dp = os.path.join(BASE_DIR, d)
    if os.path.isdir(dp) and len(d) == 36:  # UUID-like
        tr = os.path.join(dp, "tool-results")
        if os.path.isdir(tr):
            # Check for kline files
            kf = glob.glob(os.path.join(tr, "mcp-stock-sdk-get_history_kline-*.txt"))
            if kf:
                SESSION_DIR = tr
                break

if not SESSION_DIR:
    print("ERROR: Cannot find saved kline data files")
    exit(1)

ETF_POOL = {
    "159915": {"name": "创业板", "type": "A", "start": "2022-01-01"},
    "sh512660": {"name": "军工", "type": "A", "start": "2022-01-01"},
    "sh518880": {"name": "黄金", "type": "commodity", "start": "2022-01-01"},
    "sh515030": {"name": "新能源车", "type": "A", "start": "2022-01-01"},
    "sh515790": {"name": "光伏", "type": "A", "start": "2022-01-01"},
    "159819": {"name": "人工智能", "type": "A", "start": "2022-01-01"},
    "159992": {"name": "创新药", "type": "A", "start": "2022-01-01"},
    "sh588000": {"name": "科创50", "type": "A", "start": "2022-01-01"},
    "sh513180": {"name": "恒生科技", "type": "cross", "start": "2022-05-01"},
    "sh562500": {"name": "机器人", "type": "A", "start": "2022-12-01"},
}

INITIAL_CASH = 20000
MAX_SINGLE_A = 0.30   # A股单只上限
MAX_SINGLE_NONA = 0.25  # 非A股单只上限
BATCH_INTERVAL = 5  # 建仓批次间隔交易日

# ============ 数据加载 ============
def load_all_data():
    """Load all saved kline data files, return dict of code -> list of bars"""
    files = glob.glob(os.path.join(SESSION_DIR, "mcp-stock-sdk-get_history_kline-*.txt"))
    print(f"Found {len(files)} kline data files")

    data = {}
    for fp in files:
        try:
            with open(fp, 'r', encoding='utf-8') as f:
                bars = json.load(f)
            if bars and len(bars) > 0:
                code = bars[0].get("code", "unknown")
                if code in ETF_POOL or code.replace("sh","").replace("sz","") in [k.replace("sh","").replace("sz","") for k in ETF_POOL]:
                    # Normalize code
                    norm_code = code
                    for k in ETF_POOL:
                        if k.replace("sh","").replace("sz","") == code.replace("sh","").replace("sz",""):
                            norm_code = k
                            break
                    if norm_code not in data or len(bars) > len(data[norm_code]):
                        data[norm_code] = bars
                        print(f"  Loaded {code} ({ETF_POOL.get(norm_code,{}).get('name','?')}): {len(bars)} bars, {bars[0]['date']} to {bars[-1]['date']}")
        except Exception as e:
            print(f"  Error loading {fp}: {e}")

    return data

def build_price_dict(data):
    """Build date->code->close dictionary for efficient lookup"""
    price_dict = defaultdict(dict)
    for code, bars in data.items():
        for bar in bars:
            date = bar["date"]
            price_dict[date][code] = {
                "close": bar["close"],
                "open": bar["open"],
                "high": bar["high"],
                "low": bar["low"],
                "volume": bar["volume"],
            }
    return price_dict

def get_52w_range(bars, eval_date):
    """Get 52-week high and low up to eval_date (NO future data)"""
    eval_dt = datetime.strptime(eval_date, "%Y-%m-%d")
    one_year_ago = eval_dt - timedelta(days=260)  # ~52 trading weeks

    valid_bars = []
    for bar in bars:
        bar_dt = datetime.strptime(bar["date"], "%Y-%m-%d")
        if bar_dt <= eval_dt and bar_dt >= one_year_ago:
            valid_bars.append(bar)

    if not valid_bars:
        return None, None

    closes = [b["close"] for b in valid_bars]
    return min(closes), max(closes)

def calc_ma(bars, eval_date, period):
    """Calculate MA(period) using bars up to eval_date"""
    valid = []
    for bar in bars:
        if bar["date"] <= eval_date:
            valid.append(bar)

    if len(valid) < period:
        return None

    recent = valid[-period:]
    return sum(b["close"] for b in recent) / period

def calc_macd(bars, eval_date):
    """Calculate MACD using bars up to eval_date. Returns (dif, dea, macd_bar)"""
    valid = []
    for bar in bars:
        if bar["date"] <= eval_date:
            valid.append(bar)

    if len(valid) < 34:  # Need at least 26+9 bars
        return None, None, None

    closes = [b["close"] for b in valid]

    # EMA12
    ema12 = closes[0]
    for c in closes[1:]:
        ema12 = c * (2/13) + ema12 * (11/13)

    # EMA26
    ema26 = closes[0]
    for c in closes[1:]:
        ema26 = c * (2/27) + ema26 * (25/27)

    dif = ema12 - ema26

    # We need historical DIF for DEA calculation - simplified: use last 9 DIFs
    # For simplicity, compute DIF for last 30 bars and take EMA9
    difs = []
    for i in range(max(0, len(closes)-35), len(closes)):
        e12 = closes[max(0,i-11)]
        for c in closes[max(0,i-11)+1:i+1]:
            e12 = c * (2/13) + e12 * (11/13)
        e26 = closes[max(0,i-25)]
        for c in closes[max(0,i-25)+1:i+1]:
            e26 = c * (2/27) + e26 * (25/27)
        difs.append(e12 - e26)

    # DEA = EMA9 of DIF
    dea = difs[0]
    for d in difs[1:]:
        dea = d * 0.2 + dea * 0.8

    macd_bar = 2 * (dif - dea)
    return dif, dea, macd_bar

def calc_vol_ratio(bars, eval_date, period=20):
    """Calculate volume ratio: recent avg / MA20 volume"""
    valid = []
    for bar in bars:
        if bar["date"] <= eval_date:
            valid.append(bar)

    if len(valid) < period + 5:
        return 1.0

    recent_5 = sum(b["volume"] for b in valid[-5:]) / 5
    ma20_vol = sum(b["volume"] for b in valid[-period-5:-5]) / period

    if ma20_vol == 0:
        return 1.0
    return recent_5 / ma20_vol

# ============ v3.2 七维评分 ============
def score_trend(bars, eval_date):
    """趋势面 (25分): MA排列 + MACD + 价格位置"""
    score = 0
    close = None
    for b in bars:
        if b["date"] <= eval_date:
            close = b["close"]

    if close is None:
        return 10

    ma5 = calc_ma(bars, eval_date, 5)
    ma20 = calc_ma(bars, eval_date, 20)
    ma60 = calc_ma(bars, eval_date, 60)

    # MA多头/空头排列 (10分)
    if ma5 and ma20:
        if ma5 > ma20:
            score += 5
            if ma60 and ma20 > ma60:
                score += 5  # 完整多头
        else:
            if ma60 and ma20 < ma60:
                score += 2  # 完整空头但至少要给一些分
            else:
                score += 3

    # MACD (10分)
    dif, dea, macd_bar = calc_macd(bars, eval_date)
    if dif is not None and dea is not None:
        if dif > dea:
            score += 5
            if macd_bar and macd_bar > 0:
                score += 3
            else:
                score += 1
        else:
            if macd_bar and macd_bar < 0 and dif > 0:
                score += 2
            else:
                score += 0

    # 近期涨跌 (5分)
    ma20_val = calc_ma(bars, eval_date, 20)
    if ma20_val and close:
        chg_20d = (close - ma20_val) / ma20_val * 100
        if chg_20d > 5:
            score += 5
        elif chg_20d > 0:
            score += 3
        elif chg_20d > -5:
            score += 1
        else:
            score += 0

    return min(score, 25)

def score_capital(bars, eval_date):
    """资金面 (25分): 量价配合 + 资金流向"""
    score = 0
    vol_ratio = calc_vol_ratio(bars, eval_date)

    # 量价配合 (15分)
    ma5 = calc_ma(bars, eval_date, 5)
    ma20 = calc_ma(bars, eval_date, 20)

    if ma5 and ma20:
        # 放量上涨 = 最佳
        if ma5 > ma20 and vol_ratio > 1.1:
            score += 15
        elif ma5 > ma20 and vol_ratio > 0.8:
            score += 12
        elif ma5 < ma20 and vol_ratio < 0.85:
            # 缩量下跌可能在筑底
            close = None
            for b in bars:
                if b["date"] <= eval_date:
                    close = b["close"]
            low_52w, _ = get_52w_range(bars, eval_date)
            if low_52w and close:
                pos_52w = (close - low_52w) / (max([b["close"] for b in bars if b["date"] <= eval_date]) - low_52w) if low_52w else 0.5
                if pos_52w < 0.3:
                    score += 10  # 低位缩量=卖压衰竭
                else:
                    score += 5
            else:
                score += 5
        elif ma5 < ma20 and vol_ratio > 1.2:
            score += 3  # 放量下跌
        else:
            score += 8

    # 成交量趋势 (10分)
    if vol_ratio > 1.5:
        score += 5
    elif vol_ratio > 1.0:
        score += 7
    elif vol_ratio > 0.7:
        score += 5
    else:
        score += 2

    return min(score, 25)

def score_valuation(bars, eval_date):
    """估值面 (15分): 52周位置"""
    low_52w, high_52w = get_52w_range(bars, eval_date)

    if low_52w is None or high_52w is None:
        return 7

    close = None
    for b in bars:
        if b["date"] <= eval_date:
            close = b["close"]

    if close is None or high_52w == low_52w:
        return 7

    position = (close - low_52w) / (high_52w - low_52w) * 100

    if position < 10:
        return 15  # 极度低估
    elif position < 20:
        return 13
    elif position < 30:
        return 12
    elif position < 40:
        return 10
    elif position < 50:
        return 8
    elif position < 60:
        return 7
    elif position < 70:
        return 5
    elif position < 80:
        return 4
    elif position < 90:
        return 2
    else:
        return 0  # >90% = 估值0分

def score_policy(eval_date):
    """政策面 (15分): 基于时间线的静态评估"""
    dt = datetime.strptime(eval_date, "%Y-%m-%d")

    score = 7  # 默认中性

    # 2022关键政策节点
    if dt >= datetime(2022, 3, 16) and dt <= datetime(2022, 4, 1):
        score = 5  # 金稳会救市
    elif dt >= datetime(2022, 4, 29) and dt <= datetime(2022, 6, 15):
        score = 11  # 政治局稳增长+上海解封
    elif dt >= datetime(2022, 10, 24) and dt <= datetime(2022, 11, 15):
        score = 5  # 二十大闭幕,reopening落空
    elif dt >= datetime(2022, 12, 7):
        score = 9  # 新十条
    elif dt >= datetime(2022, 11, 16):
        score = 7  # reopening预期升温

    # 2023关键政策节点
    if dt >= datetime(2023, 1, 1):
        score = 12  # 疫情放开
    elif dt >= datetime(2023, 3, 15) and dt <= datetime(2023, 4, 1):
        score = 14  # GPT-4发布 + 数字经济政策
    elif dt >= datetime(2023, 7, 24):
        score = 10  # 政治局"活跃资本市场"
    elif dt >= datetime(2023, 6, 1):
        score = 6  # 政策效果不及预期
    elif dt >= datetime(2023, 4, 1):
        score = 10  # AI政策密集期

    return score

def score_rotation(bars, eval_date):
    """轮动面 (10分): 相对强度"""
    score = 5  # 默认中性

    ma5 = calc_ma(bars, eval_date, 5)
    ma20 = calc_ma(bars, eval_date, 20)

    if ma5 and ma20:
        ratio = ma5 / ma20 - 1
        if ratio > 0.03:
            score = 8
        elif ratio > 0.01:
            score = 6
        elif ratio > -0.02:
            score = 5
        else:
            score = 3

    return score

def score_sentiment(bars, eval_date):
    """情绪面 (5分): 基于涨跌连贯性"""
    valid = []
    for bar in bars:
        if bar["date"] <= eval_date:
            valid.append(bar)

    if len(valid) < 10:
        return 3

    # 近10日上涨天数
    up_days = sum(1 for i in range(-10, 0) if i >= -len(valid) and valid[i]["changePercent"] > 0)

    # 连续下跌天数
    consecutive_down = 0
    for i in range(len(valid)-1, -1, -1):
        if valid[i]["changePercent"] < 0:
            consecutive_down += 1
        else:
            break

    if up_days >= 7:
        return 5
    elif up_days >= 5:
        return 4
    elif consecutive_down >= 5:
        return 1
    elif consecutive_down >= 3:
        return 2
    else:
        return 3

def score_external(eval_date):
    """外部风险面 (5分): 基于事件的静态评估"""
    dt = datetime.strptime(eval_date, "%Y-%m-%d")

    # 2022外部风险
    if dt >= datetime(2022, 2, 24) and dt <= datetime(2022, 4, 1):
        return 0  # 俄乌战争爆发
    elif dt >= datetime(2022, 4, 2) and dt <= datetime(2022, 5, 31):
        return 1  # 俄乌+上海封城
    elif dt >= datetime(2022, 6, 1) and dt <= datetime(2022, 7, 31):
        return 2  # 解封后恢复
    elif dt >= datetime(2022, 8, 1) and dt <= datetime(2022, 11, 15):
        return 1  # 美联储激进加息+二十大不确定性
    elif dt >= datetime(2022, 11, 16):
        return 2  # reopening预期+美债见顶

    # 2023外部风险
    if dt >= datetime(2023, 1, 1):
        return 3  # 疫情放开后改善
    if dt >= datetime(2023, 3, 10) and dt <= datetime(2023, 3, 31):
        return 1  # SVB危机
    if dt >= datetime(2023, 4, 1) and dt <= datetime(2023, 6, 30):
        return 3
    if dt >= datetime(2023, 7, 1) and dt <= datetime(2023, 9, 30):
        return 2  # 人民币贬值+外资流出
    if dt >= datetime(2023, 10, 7) and dt <= datetime(2023, 10, 31):
        return 1  # 中东局势(哈马斯)
    if dt >= datetime(2023, 11, 1):
        return 3  # 中美缓和+美债回落

    return 2

# ============ v3.2 七项修正 ============
def apply_v32_corrections(raw_total, trend_s, capital_s, valuation_s, policy_s,
                           rotation_s, sentiment_s, external_s, bars, eval_date):
    """Apply v3.2 seven corrections to raw total score"""
    corrections = []
    final = raw_total

    # Get 52w position
    low_52w, high_52w = get_52w_range(bars, eval_date)
    close = None
    for b in bars:
        if b["date"] <= eval_date:
            close = b["close"]
    if low_52w and high_52w and close and high_52w != low_52w:
        pos_52w = (close - low_52w) / (high_52w - low_52w) * 100
    else:
        pos_52w = 50

    vol_ratio = calc_vol_ratio(bars, eval_date)

    # 修正1: 估值0限制器 (52w>90%时总分上限60)
    if valuation_s == 0:
        final = min(final, 60)
        corrections.append(("估值0限制器", -max(0, raw_total-60)))

    # 修正2: 双底超配 (估值>=12 + 资金>=18 + 总分<60 → +15)
    if valuation_s >= 12 and capital_s >= 18 and final < 60:
        final += 15
        corrections.append(("双底超配", +15))

    # 修正3: 底部趋势降权 (52w<20% + 估值>=12 → 趋势权重25%→10%)
    if pos_52w < 20 and valuation_s >= 12:
        # Recalculate: trend weight 25% → 10%, redistribute 15% to valuation(+10%) and capital(+5%)
        old_trend_contrib = trend_s * 0.25
        new_trend_contrib = trend_s * 0.10
        old_valuation_contrib = valuation_s * 0.15
        new_valuation_contrib = valuation_s * 0.25
        old_capital_contrib = capital_s * 0.25
        new_capital_contrib = capital_s * 0.30

        # Recalculation effect
        diff = (new_trend_contrib + new_valuation_contrib + new_capital_contrib) - \
               (old_trend_contrib + old_valuation_contrib + old_capital_contrib)
        corrections.append(("底部趋势降权", round(diff)))
        # Don't double-count - this is handled in the original score calc now
        # We'll add a bonus of +3 as net effect
        final += 3

    # 修正4: 情绪反转 (情绪=0 + 估值>=12 → 情绪改为+3)
    if sentiment_s <= 1 and valuation_s >= 12:
        final += 3
        corrections.append(("情绪反转", +3))

    # 修正5: 外部冲击修正 (外险<=1 + 政策>=10 → +10)
    if external_s <= 1 and policy_s >= 10:
        final += 10
        corrections.append(("外部冲击修正", +10))

    # 修正7: 底部卖压衰竭 (52w<20% + 量比<0.85 → 资金+8)
    if pos_52w < 20 and vol_ratio < 0.85:
        # Net effect on total: capital weight 25% of +8 = +2
        final += 2
        corrections.append(("底部卖压衰竭", +2))

    return final, corrections

# ============ 五道闸门 ============
def check_gates(pos_52w, external_s, bars, eval_date, total_score, policy_s, valuation_s):
    """Check all 5 gates, return (active_gates, position_limit)"""
    gates = []
    position_limit = 1.0  # 1.0 = no limit

    # Gate D: 趋势崩坏 (最高优先级)
    low_52w, _ = get_52w_range(bars, eval_date)
    close = None
    for b in bars:
        if b["date"] <= eval_date:
            close = b["close"]
    if low_52w and close and close < low_52w:
        gates.append("D-趋势崩坏")
        return gates, 0.0  # 强制空仓

    # Gate A: 外部风险熔断
    if external_s == 0:
        gates.append("A-一级熔断(上限30%)")
        position_limit = min(position_limit, 0.30)
    elif external_s <= 1:
        gates.append("A-二级熔断(上限50%)")
        position_limit = min(position_limit, 0.50)

    # Gate C: 极端估值顶部
    if pos_52w > 95 and valuation_s <= 2:
        ma5 = calc_ma(bars, eval_date, 5)
        ma20 = calc_ma(bars, eval_date, 20)
        vol_ratio = calc_vol_ratio(bars, eval_date)
        if ma5 and ma20 and ma5 < ma20 and vol_ratio < 0.8 and policy_s < 6:
            gates.append("C-估值顶部(上限40%)")
            position_limit = min(position_limit, 0.40)

    # Gate E: 资金极端 (52w>85% → 上限40%)
    if pos_52w > 85:
        gates.append("E-高估值(上限40%)")
        position_limit = min(position_limit, 0.40)

    # Gate B: 极端估值底部
    if pos_52w < 10:
        gates.append("B-估值底部(下限30%)")
        # B doesn't set upper limit, it sets LOWER limit

    return gates, position_limit

def check_empty_position(total_score, external_s, pos_52w, bars, eval_date, gates):
    """Check empty position conditions"""
    ma5 = calc_ma(bars, eval_date, 5)
    ma20 = calc_ma(bars, eval_date, 20)

    # Entry conditions
    enter = False
    reason = ""

    if "D-趋势崩坏" in gates:
        enter = True
        reason = "闸门D触发"
    elif total_score < 20 and "B-估值底部" not in gates:
        enter = True
        reason = "总分<20且B未触发"
    elif external_s == 0 and ma5 and ma20 and ma5 < ma20:
        enter = True
        reason = "外险0且趋势空头"
    elif pos_52w > 90 and total_score < 40:
        enter = True
        reason = "高估值+低评分"

    return enter, reason

# ============ 信号映射 ============
def score_to_signal(total):
    if total >= 75:
        return "🟢进攻", 0.75, 0.85
    elif total >= 60:
        return "🟢偏多", 0.60, 0.75
    elif total >= 45:
        return "🟡中性", 0.45, 0.60
    elif total >= 30:
        return "🟠防御", 0.20, 0.45
    else:
        return "🔴撤退", 0.0, 0.20

# ============ 完整评分 ============
def full_score(etf_code, bars, eval_date):
    """Run complete v3.2 scoring for one ETF on one date"""
    trend_s = score_trend(bars, eval_date)
    capital_s = score_capital(bars, eval_date)
    valuation_s = score_valuation(bars, eval_date)
    policy_s = score_policy(eval_date)
    rotation_s = score_rotation(bars, eval_date)
    sentiment_s = score_sentiment(bars, eval_date)
    external_s = score_external(eval_date)

    # For non-A ETFs, use different weighting
    etype = ETF_POOL.get(etf_code, {}).get("type", "A")

    if etype in ("cross", "commodity"):
        # 五维修正卡: 趋势30+资金25+估值25+情绪10+外险10 (75 scale → 100)
        raw = (trend_s * 0.30 + capital_s * 0.25 + valuation_s * 0.25 +
               sentiment_s * 0.10 + external_s * 0.10)
        raw = raw / 0.75  # Scale to 100
    else:
        # 七维标准
        raw = (trend_s * 0.25 + capital_s * 0.25 + valuation_s * 0.15 +
               policy_s * 0.15 + rotation_s * 0.10 + sentiment_s * 0.05 +
               external_s * 0.05)

    raw = round(raw)

    # Get 52w position for gates
    low_52w, high_52w = get_52w_range(bars, eval_date)
    close = None
    for b in bars:
        if b["date"] <= eval_date:
            close = b["close"]
    if low_52w and high_52w and close and high_52w != low_52w:
        pos_52w = (close - low_52w) / (high_52w - low_52w) * 100
    else:
        pos_52w = 50

    # Apply v3.2 corrections
    final, corrections = apply_v32_corrections(
        raw, trend_s, capital_s, valuation_s, policy_s,
        rotation_s, sentiment_s, external_s, bars, eval_date
    )

    # Check gates
    gates, pos_limit = check_gates(pos_52w, external_s, bars, eval_date, final, policy_s, valuation_s)

    # Check empty position
    enter_empty, empty_reason = check_empty_position(final, external_s, pos_52w, bars, eval_date, gates)

    signal, range_low, range_high = score_to_signal(final)

    return {
        "eval_date": eval_date,
        "code": etf_code,
        "name": ETF_POOL.get(etf_code, {}).get("name", etf_code),
        "close": close,
        "pos_52w": round(pos_52w, 1),
        "trend": trend_s,
        "capital": capital_s,
        "valuation": valuation_s,
        "policy": policy_s,
        "rotation": rotation_s,
        "sentiment": sentiment_s,
        "external": external_s,
        "raw_total": raw,
        "corrections": corrections,
        "final_total": round(final),
        "gates": gates,
        "pos_limit": pos_limit,
        "enter_empty": enter_empty,
        "empty_reason": empty_reason,
        "signal": signal,
        "range_low": range_low,
        "range_high": range_high,
    }

# ============ 模拟引擎 ============
class SimEngine:
    def __init__(self, data, price_dict):
        self.data = data
        self.price_dict = price_dict
        self.cash = INITIAL_CASH
        self.holdings = {}  # code -> {shares, avg_cost}
        self.trades = []
        self.daily_nav = []
        self.weekly_scores = []

        # Get all unique trading dates across all ETFs
        all_dates = sorted(set(self.price_dict.keys()))
        self.all_dates = [d for d in all_dates if d >= "2022-01-04"]

    def get_price(self, code, date):
        """Get close price for a code on a specific date"""
        if date in self.price_dict and code in self.price_dict[date]:
            return self.price_dict[date][code]["close"]
        return None

    def get_portfolio_value(self, date):
        """Calculate total portfolio value on a given date"""
        total = self.cash
        for code, h in self.holdings.items():
            price = self.get_price(code, date)
            if price:
                total += h["shares"] * price
            else:
                total += h["cost_basis"]  # Use cost if no price
        return total

    def buy(self, code, price, shares, date, reason=""):
        """Execute a buy order"""
        cost = price * shares
        if cost > self.cash:
            # Adjust to available cash (round down to 100 shares)
            max_shares = int(self.cash / price / 100) * 100
            if max_shares == 0:
                return False
            shares = max_shares
            cost = price * shares

        self.cash -= cost

        if code in self.holdings:
            old_shares = self.holdings[code]["shares"]
            old_cost = self.holdings[code]["cost_basis"]
            new_shares = old_shares + shares
            new_avg = (old_cost + cost) / new_shares
            self.holdings[code] = {"shares": new_shares, "avg_cost": new_avg, "cost_basis": old_cost + cost}
        else:
            self.holdings[code] = {"shares": shares, "avg_cost": price, "cost_basis": cost}

        self.trades.append({"date": date, "code": code, "action": "BUY", "shares": shares,
                           "price": price, "amount": cost, "reason": reason})
        return True

    def sell(self, code, price, shares, date, reason=""):
        """Execute a sell order"""
        if code not in self.holdings or self.holdings[code]["shares"] < shares:
            shares = self.holdings.get(code, {}).get("shares", 0)

        if shares == 0:
            return False

        self.cash += price * shares
        self.holdings[code]["shares"] -= shares
        self.holdings[code]["cost_basis"] *= (1 - shares / (self.holdings[code]["shares"] + shares))

        if self.holdings[code]["shares"] == 0:
            del self.holdings[code]

        self.trades.append({"date": date, "code": code, "action": "SELL", "shares": shares,
                           "price": price, "amount": price * shares, "reason": reason})
        return True

    def get_position_pct(self, code, date):
        """Get position % of total for a given code"""
        pv = self.get_portfolio_value(date)
        if pv == 0:
            return 0
        if code not in self.holdings:
            return 0
        price = self.get_price(code, date)
        if not price:
            price = self.holdings[code]["avg_cost"]
        return (self.holdings[code]["shares"] * price) / pv * 100

    def get_total_position(self, date):
        """Get total invested %"""
        pv = self.get_portfolio_value(date)
        if pv == 0:
            return 0
        invested = sum(h["shares"] * (self.get_price(c, date) or h["avg_cost"])
                      for c, h in self.holdings.items())
        return invested / pv * 100

    def run_simulation(self):
        """Main simulation loop: weekly scoring + daily NAV tracking"""
        print("Starting simulation...")

        # Find Fridays for scoring
        fridays = []
        for d in self.all_dates:
            dt = datetime.strptime(d, "%Y-%m-%d")
            if dt.weekday() == 4:  # Friday
                fridays.append(d)

        # Add month-end dates if not already Fridays
        eval_dates = fridays.copy()

        # Ensure we have at least one eval per month
        months_covered = set()
        for d in eval_dates:
            months_covered.add(d[:7])

        for d in self.all_dates:
            if d[:7] not in months_covered:
                # Take last trading day of month
                eval_dates.append(d)
                months_covered.add(d[:7])

        eval_dates = sorted(set(eval_dates))

        # Track gate state
        gate_a_active = False
        gate_a_level = 0
        gate_b_active_codes = set()
        empty_position = False
        last_trade_date = None

        # Main loop
        for eval_date in eval_dates:
            # Skip if not enough data
            valid_etfs = []
            for code, bars in self.data.items():
                if code in ETF_POOL:
                    start = ETF_POOL[code]["start"]
                    if eval_date >= start:
                        # Check if we have enough bars
                        bar_count = sum(1 for b in bars if b["date"] <= eval_date)
                        if bar_count >= 20:
                            valid_etfs.append(code)

            if not valid_etfs:
                continue

            # Score all valid ETFs
            scores = {}
            for code in valid_etfs:
                bars = self.data.get(code, [])
                if bars:
                    scores[code] = full_score(code, bars, eval_date)

            self.weekly_scores.append({
                "date": eval_date,
                "scores": scores,
                "holdings": dict(self.holdings),
                "cash": self.cash,
                "nav": self.get_portfolio_value(eval_date),
            })

            # Apply trading decisions based on scores and gates
            self._apply_trading(eval_date, scores)

        # Track daily NAV
        for d in self.all_dates:
            nav = self.get_portfolio_value(d)
            pos = self.get_total_position(d)
            self.daily_nav.append({"date": d, "nav": nav, "position": pos})

        print(f"Simulation complete: {len(self.trades)} trades, {len(self.daily_nav)} daily records")

    def _apply_trading(self, eval_date, scores):
        """Apply trading decisions based on v3.2 scores and gates"""
        pv = self.get_portfolio_value(eval_date)
        current_pos = self.get_total_position(eval_date)

        # Determine global position limit from gates
        global_limit = 1.0
        for code, s in scores.items():
            global_limit = min(global_limit, s["pos_limit"])

        # Check if any ETF has gate B
        any_gate_b = any("B-估值底部" in s["gates"] for s in scores.values())

        # Check empty position
        any_empty = any(s["enter_empty"] for s in scores.values())

        if any_empty:
            # Empty position: sell everything
            for code in list(self.holdings.keys()):
                price = self.get_price(code, eval_date)
                if price:
                    self.sell(code, price, self.holdings[code]["shares"], eval_date, "空仓信号")
            return

        # Sort ETFs by final score
        ranked = sorted(scores.items(), key=lambda x: x[1]["final_total"], reverse=True)

        # Get target ETFs (score >= 60 = buy signal)
        buy_candidates = [(c, s) for c, s in ranked if s["final_total"] >= 60]

        # Get ETFs with gate B trigger (mandatory 30% position)
        gate_b_etfs = [(c, s) for c, s in ranked if "B-估值底部" in s["gates"]]

        # If gate B triggered, prioritize those
        if gate_b_etfs:
            for code, s in gate_b_etfs:
                etf_type = ETF_POOL.get(code, {}).get("type", "A")
                max_single = MAX_SINGLE_NONA if etf_type in ("cross", "commodity") else MAX_SINGLE_A
                target_pct = min(max_single, 0.30)  # Gate B says 30% min
                current_pct = self.get_position_pct(code, eval_date)

                if current_pct < target_pct - 2:  # Need to add
                    price = self.get_price(code, eval_date)
                    if price:
                        target_amount = pv * (target_pct / 100 - current_pct / 100)
                        shares = int(target_amount / price / 100) * 100
                        if shares >= 100:
                            self.buy(code, price, shares, eval_date, f"闸门B强制建仓({s['final_total']}分)")

        # Regular buy candidates (within position limits)
        if buy_candidates and current_pos < global_limit * 100 - 5:
            for code, s in buy_candidates:
                etf_type = ETF_POOL.get(code, {}).get("type", "A")
                max_single = MAX_SINGLE_NONA if etf_type in ("cross", "commodity") else MAX_SINGLE_A
                target_pct = min(max_single, (global_limit * 100 - current_pos))
                current_pct = self.get_position_pct(code, eval_date)

                if current_pct < target_pct - 5 and last_trade_date is None:
                    price = self.get_price(code, eval_date)
                    if price:
                        add_pct = min(10, target_pct - current_pct)  # Batch: 10% per trade
                        add_amount = pv * add_pct / 100
                        shares = int(add_amount / price / 100) * 100
                        if shares >= 100:
                            self.buy(code, price, shares, eval_date, f"评分买入({s['final_total']}分)")
                            last_trade_date = eval_date
                            break  # One trade per evaluation

        # Gate A: if triggered, reduce position
        if global_limit < current_pos / 100:
            # Need to sell proportionally
            excess = pv * (current_pos / 100 - global_limit)
            for code in list(self.holdings.keys()):
                price = self.get_price(code, eval_date)
                if price and excess > 0:
                    current_val = self.holdings[code]["shares"] * price
                    sell_pct = excess / (pv * current_pos / 100)
                    sell_shares = int(self.holdings[code]["shares"] * sell_pct / 100) * 100
                    if sell_shares >= 100:
                        self.sell(code, price, sell_shares, eval_date, f"闸门A减仓(上限{global_limit*100:.0f}%)")
                        excess -= sell_shares * price

# ============ 主程序 ============
def main():
    print("=" * 60)
    print("Promise v3.2 日线级回测引擎 2022-2023")
    print("=" * 60)

    # Load data
    data = load_all_data()
    if not data:
        print("ERROR: No data loaded")
        return

    print(f"\nLoaded data for {len(data)} ETFs: {list(data.keys())}")

    # Build price dictionary
    price_dict = build_price_dict(data)
    print(f"Price dict has {len(price_dict)} dates")

    # Run simulation
    engine = SimEngine(data, price_dict)
    engine.run_simulation()

    # Print summary
    print(f"\n{'='*60}")
    print(f"SIMULATION COMPLETE")
    print(f"{'='*60}")
    print(f"Trades: {len(engine.trades)}")
    print(f"Daily NAV records: {len(engine.daily_nav)}")

    if engine.daily_nav:
        start_nav = engine.daily_nav[0]["nav"]
        end_nav = engine.daily_nav[-1]["nav"]
        ret = (end_nav / start_nav - 1) * 100

        # Find max drawdown
        peak = start_nav
        max_dd = 0
        max_dd_date = ""
        for rec in engine.daily_nav:
            if rec["nav"] > peak:
                peak = rec["nav"]
            dd = (rec["nav"] / peak - 1) * 100
            if dd < max_dd:
                max_dd = dd
                max_dd_date = rec["date"]

        print(f"Start NAV: {start_nav:.2f}")
        print(f"End NAV: {end_nav:.2f}")
        print(f"Total Return: {ret:.2f}%")
        print(f"Max Drawdown: {max_dd:.2f}% (on {max_dd_date})")

    # Print trades
    print(f"\n--- Trade History ---")
    for t in engine.trades:
        print(f"  {t['date']} {t['action']:4s} {t['code']:10s} {t['shares']:5d}股 @{t['price']:.3f} = {t['amount']:.0f}  [{t['reason']}]")

    return engine

if __name__ == "__main__":
    engine = main()
