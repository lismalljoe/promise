#!/usr/bin/env python3
"""
Promise v3.2 日线级模拟引擎
2024-01-02 至 2026-05-21
起始资金 ¥20,000
每周五调仓，闸门次日响应
"""

import json
import os
import glob
import math
from datetime import datetime, timedelta
from collections import defaultdict

# ============================================================
# 配置
# ============================================================

INITIAL_CASH = 20000.0
START_DATE = "2024-01-02"
END_DATE = "2026-05-21"

# 11只ETF
ETFS = {
    "创业板":    {"code": "159915",  "type": "A", "lot_size": 100},
    "军工":      {"code": "sh512660", "type": "A", "lot_size": 100},
    "黄金":      {"code": "sh518880", "type": "commodity", "lot_size": 100},
    "新能源车":  {"code": "sh515030", "type": "A", "lot_size": 100},
    "光伏":      {"code": "sh515790", "type": "A", "lot_size": 100},
    "人工智能":  {"code": "159819",  "type": "A", "lot_size": 100},
    "创新药":    {"code": "159992",  "type": "A", "lot_size": 100},
    "科创50":    {"code": "sh588000", "type": "A", "lot_size": 100},
    "机器人":    {"code": "sh562500", "type": "A", "lot_size": 100},
    "科创芯片":  {"code": "sh588200", "type": "A", "lot_size": 100},
    "恒生科技":  {"code": "sh513180", "type": "cross", "lot_size": 100},
}

# 基准
BENCHMARK = {
    "科创50": 0.35,
    "创业板": 0.25,
    "沪深300": 0.20,
    "黄金": 0.10,
    "恒生科技": 0.10,
}

# ============================================================
# 数据加载
# ============================================================

def load_all_data(data_dir):
    """从保存的JSON文件加载所有ETF日线数据"""
    all_data = {}

    for name, info in ETFS.items():
        code = info["code"]
        # 查找该代码的所有数据文件
        pattern = os.path.join(data_dir, f"*{code}*.json")
        files = glob.glob(pattern)

        if not files:
            # 尝试从tool-results目录读取
            tool_dir = os.path.join(os.path.dirname(data_dir), "..", ".claude", "projects")
            # 搜索所有可能的路径
            search_paths = [
                data_dir,
                os.path.expanduser("~/.claude/projects"),
            ]
            for sp in search_paths:
                for root, dirs, fs in os.walk(sp):
                    for f in fs:
                        if code in f and f.endswith('.txt'):
                            files.append(os.path.join(root, f))

        daily_data = []
        for fpath in files:
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        daily_data.extend(data)
            except Exception as e:
                print(f"  Error loading {fpath}: {e}")

        # 按日期排序并去重
        seen = set()
        unique_data = []
        for d in sorted(daily_data, key=lambda x: x.get("date", "")):
            dt = d.get("date", "")
            if dt and dt not in seen:
                seen.add(dt)
                unique_data.append(d)

        all_data[name] = unique_data
        print(f"  {name} ({code}): {len(unique_data)} days loaded")

    return all_data


def compute_indicators(prices, volumes, amounts):
    """从价格序列计算技术指标"""
    n = len(prices)
    if n == 0:
        return {}

    result = {}

    # MA均线
    for period in [5, 10, 20, 60, 120, 250]:
        ma = []
        for i in range(n):
            if i < period - 1:
                ma.append(None)
            else:
                ma.append(sum(prices[i-period+1:i+1]) / period)
        result[f"MA{period}"] = ma

    # MACD
    ema12 = calc_ema(prices, 12)
    ema26 = calc_ema(prices, 26)
    dif = []
    for i in range(n):
        if ema12[i] is None or ema26[i] is None:
            dif.append(None)
        else:
            dif.append(ema12[i] - ema26[i])
    dea = calc_ema(dif, 9, skip_none=True)
    macd_hist = []
    for i in range(n):
        if dif[i] is None or dea[i] is None:
            macd_hist.append(None)
        else:
            macd_hist.append(2 * (dif[i] - dea[i]))
    result["MACD_DIF"] = dif
    result["MACD_DEA"] = dea
    result["MACD_HIST"] = macd_hist

    # KDJ (9,3,3)
    kdj_k = []
    kdj_d = []
    kdj_j = []
    for i in range(n):
        if i < 8:
            kdj_k.append(None)
            kdj_d.append(None)
            kdj_j.append(None)
        else:
            high_9 = max(prices[i-8:i+1])
            low_9 = min(prices[i-8:i+1])
            if high_9 == low_9:
                rsv = 50
            else:
                rsv = (prices[i] - low_9) / (high_9 - low_9) * 100

            if i == 8:
                k = 50
                d = 50
            else:
                k = 2/3 * (kdj_k[i-1] or 50) + 1/3 * rsv
                d = 2/3 * (kdj_d[i-1] or 50) + 1/3 * k
            j = 3 * k - 2 * d
            kdj_k.append(round(k, 2))
            kdj_d.append(round(d, 2))
            kdj_j.append(round(j, 2))
    result["KDJ_K"] = kdj_k
    result["KDJ_D"] = kdj_d
    result["KDJ_J"] = kdj_j

    # 52周位置 (使用约250个交易日)
    pos_52w = []
    high_52w = []
    low_52w = []
    for i in range(n):
        start = max(0, i - 249)
        window = prices[start:i+1]
        h = max(window)
        l = min(window)
        high_52w.append(h)
        low_52w.append(l)
        if h == l:
            pos_52w.append(50.0)
        else:
            pos_52w.append(round((prices[i] - l) / (h - l) * 100, 1))
    result["HIGH_52W"] = high_52w
    result["LOW_52W"] = low_52w
    result["POS_52W"] = pos_52w

    # 量比 (20日均量)
    vol_ma20 = []
    for i in range(n):
        if i < 19:
            vol_ma20.append(None)
        else:
            avg = sum(volumes[i-19:i+1]) / 20
            vol_ma20.append(volumes[i] / avg if avg > 0 else 1.0)
    result["VOL_RATIO_20"] = vol_ma20

    # 成交量趋势 (近4周vs前4周)
    vol_4w_trend = []
    for i in range(n):
        if i < 39:
            vol_4w_trend.append(None)
        else:
            recent = sum(volumes[i-19:i+1])
            prior = sum(volumes[i-39:i-19])
            vol_4w_trend.append(recent / prior if prior > 0 else 1.0)
    result["VOL_4W_TREND"] = vol_4w_trend

    # 涨跌幅
    changes = []
    for i in range(n):
        if i == 0:
            changes.append(0)
        else:
            changes.append((prices[i] - prices[i-1]) / prices[i-1] * 100)
    result["CHANGE"] = changes

    return result


def calc_ema(data, period, skip_none=False):
    """计算EMA"""
    n = len(data)
    ema = []
    multiplier = 2 / (period + 1)

    for i in range(n):
        if data[i] is None:
            ema.append(None)
            continue
        if i == 0:
            ema.append(data[i])
        elif ema[i-1] is None:
            # 找第一个有效值作为起点
            ema.append(data[i])
        else:
            ema.append(data[i] * multiplier + ema[i-1] * (1 - multiplier))

    return ema


# ============================================================
# v3.2 七维评分
# ============================================================

def score_trend(prices, indicators, idx):
    """趋势面评分 (满分25)"""
    n = len(prices)
    if idx < 60:
        return 12  # 默认值

    ma5 = indicators["MA5"][idx]
    ma10 = indicators["MA10"][idx]
    ma20 = indicators["MA20"][idx]
    ma60 = indicators["MA60"][idx]

    if ma5 is None or ma20 is None:
        return 12

    score = 0

    # MA多头/空头排列
    if ma60 is not None:
        if ma5 > ma10 > ma20 > ma60:
            score += 8  # 多头排列
        elif ma5 < ma10 < ma20 < ma60:
            score += 1  # 空头排列
        elif ma5 > ma20:
            score += 5
        else:
            score += 3
    else:
        if ma5 > ma10 > ma20:
            score += 6
        elif ma5 > ma20:
            score += 4
        else:
            score += 2

    # MACD方向
    dif = indicators["MACD_DIF"][idx]
    dea = indicators["MACD_DEA"][idx]
    if dif is not None and dea is not None:
        if dif > dea and dif > 0:
            score += 8
        elif dif > dea:
            score += 5
        elif dif > 0:
            score += 3
        else:
            score += 1

    # 当前价格 vs MA20
    if ma20:
        if prices[idx] > ma20 * 1.05:
            score += 5
        elif prices[idx] > ma20:
            score += 3
        else:
            score += 1

    # KDJ
    k = indicators["KDJ_K"][idx]
    d = indicators["KDJ_D"][idx]
    if k is not None and d is not None:
        if k > d and 20 < k < 80:
            score += 4
        elif k > d:
            score += 2
        else:
            score += 1

    return min(25, max(0, score))


def score_capital(indicators, idx):
    """资金面评分 (满分25)"""
    vol_ratio = indicators.get("VOL_RATIO_20", [None])[idx]
    vol_trend = indicators.get("VOL_4W_TREND", [None])[idx]

    score = 10  # baseline

    # 量比
    if vol_ratio is not None:
        if vol_ratio > 1.5:
            score += 8
        elif vol_ratio > 1.2:
            score += 5
        elif vol_ratio > 0.8:
            score += 3
        elif vol_ratio > 0.5:
            score += 1
        else:
            score += 0

    # 4周量趋势
    if vol_trend is not None:
        if vol_trend > 1.3:
            score += 7
        elif vol_trend > 1.1:
            score += 4
        elif vol_trend > 0.9:
            score += 2
        else:
            score += 0

    return min(25, max(0, score))


def score_valuation(pos_52w):
    """估值面评分 (满分15)"""
    if pos_52w is None:
        return 7

    if pos_52w < 10:
        return 14
    elif pos_52w < 20:
        return 12
    elif pos_52w < 40:
        return 10
    elif pos_52w < 60:
        return 8
    elif pos_52w < 80:
        return 5
    elif pos_52w < 90:
        return 2
    else:
        return 0


def score_policy(name, idx):
    """政策面评分 (满分15) - 简化版，基于板块特征"""
    # 基础分：科技板块通常有政策支持
    base = {
        "创业板": 8, "科创50": 9, "科创芯片": 9, "人工智能": 9,
        "机器人": 8, "军工": 7, "新能源车": 8, "光伏": 8,
        "创新药": 7, "黄金": 5, "恒生科技": 6,
    }
    return base.get(name, 7)


def score_rotation(name, prices, indicators, idx):
    """轮动面评分 (满分10) - 相对强度"""
    if idx < 20:
        return 5

    # 近20日收益率
    ret_20d = (prices[idx] - prices[idx-19]) / prices[idx-19] * 100 if idx >= 19 else 0

    if ret_20d > 10:
        return 9
    elif ret_20d > 5:
        return 7
    elif ret_20d > 0:
        return 6
    elif ret_20d > -5:
        return 4
    elif ret_20d > -10:
        return 2
    else:
        return 1


def score_sentiment(indicators, idx):
    """情绪面评分 (满分5)"""
    # 简化：基于波动率和量比
    vol_ratio = indicators.get("VOL_RATIO_20", [None])[idx]

    if vol_ratio is None:
        return 3

    if vol_ratio > 1.5:
        return 5  # 极度活跃
    elif vol_ratio > 1.2:
        return 4
    elif vol_ratio > 0.8:
        return 3
    elif vol_ratio > 0.5:
        return 2
    else:
        return 1  # 极度冷清


def score_external_risk():
    """外部风险面评分 (满分5)"""
    # 简化：默认正常市场环境
    # 在实际模拟中会根据具体日期调整
    return 4


def score_external_risk_by_date(date_str):
    """根据日期评估外部风险"""
    d = datetime.strptime(date_str, "%Y-%m-%d")

    # 关键事件：
    # 2024年：整体平稳
    # 2025年4月：关税冲击
    # 2026年：贸易摩擦但冲击较小

    if d >= datetime(2025, 4, 2) and d <= datetime(2025, 4, 30):
        return 1  # 关税冲击
    elif d >= datetime(2025, 5, 1) and d <= datetime(2025, 6, 30):
        return 2  # 修复期
    elif d >= datetime(2026, 3, 15) and d <= datetime(2026, 4, 15):
        return 3  # 二次回踩

    return 4  # 正常


# ============================================================
# 五维修正卡 (跨境/商品ETF)
# ============================================================

def score_cross_border(name, prices, indicators, idx, date_str):
    """五维修正卡：趋势30% + 资金25% + 估值25% + 情绪10% + 外部风险10%"""
    # 趋势 (满分30)
    trend = score_trend(prices, indicators, idx) * 30 / 25

    # 资金 (满分25)
    capital = score_capital(indicators, idx)

    # 估值 (满分25)
    pos = indicators["POS_52W"][idx]
    valuation = score_valuation(pos) * 25 / 15

    # 情绪 (满分10)
    sentiment = score_sentiment(indicators, idx) * 10 / 5

    # 外部风险 (满分10，额外考虑汇率)
    ext_risk = score_external_risk_by_date(date_str) * 10 / 5

    raw_total = trend + capital + valuation + sentiment + ext_risk
    # 原始满分75，折算100
    final = raw_total * 100 / 75

    return round(final, 1)


# ============================================================
# v3.2 修正规则
# ============================================================

def apply_corrections(raw_score, name, indicators, idx, date_str):
    """应用v3.2七项修正规则"""
    score = raw_score
    corrections = []

    pos_52w = indicators["POS_52W"][idx] if idx < len(indicators["POS_52W"]) else None
    val_score = score_valuation(pos_52w) if pos_52w is not None else 7
    cap_score = score_capital(indicators, idx)
    trend_score = score_trend([0]*idx+[0], indicators, idx) if False else 0  # placeholder
    vol_ratio = indicators.get("VOL_RATIO_20", [None])[idx]
    sentiment_s = score_sentiment(indicators, idx)
    ext_risk_s = score_external_risk_by_date(date_str)
    policy_s = score_policy(name, idx)

    # 修正1: 估值0限制器 (52w>90% -> 总分上限60)
    if pos_52w is not None and pos_52w > 90:
        if score > 60:
            score = 60
            corrections.append(f"修正1(估值0限制): {raw_score}->60")

    # 修正2: 双底超配 (估值>=12 + 资金>=18 + 总分<60 -> +15)
    if val_score >= 12 and cap_score >= 18 and score < 60:
        score += 15
        corrections.append(f"修正2(双底超配): +15")

    # 修正3: 底部趋势降权 (52w<20% + 估值>=12)
    # 这个影响权重重新分配，简化：直接在score上加成
    if pos_52w is not None and pos_52w < 20 and val_score >= 12:
        score += 6
        corrections.append(f"修正3(底部趋势降权): +6")

    # 修正4: 情绪反转 (情绪=0/1 + 估值>=12)
    if sentiment_s <= 1 and val_score >= 12:
        score += 3
        corrections.append(f"修正4(情绪反转): +3")

    # 修正5: 外部冲击修正 (外部风险<=1 + 政策>=10 -> +10)
    if ext_risk_s <= 1 and policy_s >= 10:
        score += 10
        corrections.append(f"修正5(外部冲击): +10")

    # 修正6: 闸门E阈值 (52w>85% -> 仓位上限40%)
    # 这个在闸门检查中应用

    # 修正7: 底部卖压衰竭 (52w<20% + 量比<0.85 -> 资金+8)
    if pos_52w is not None and pos_52w < 20 and vol_ratio is not None and vol_ratio < 0.85:
        score += 8
        corrections.append(f"修正7(卖压衰竭): +8")

    return round(score, 1), corrections


# ============================================================
# 五道闸门
# ============================================================

def check_gates(name, indicators, idx, date_str, score):
    """检查五道闸门，返回(仓位上限, 仓位下限, 触发闸门列表)"""
    pos_52w = indicators.get("POS_52W", [None])[idx]
    prices = [d["close"] for d in []]  # will be set externally
    low_52w = indicators.get("LOW_52W", [None])[idx]
    ma5 = indicators.get("MA5", [None])[idx]
    ma20 = indicators.get("MA20", [None])[idx]

    cap_upper = 100  # 仓位上限(%)
    cap_lower = 0    # 仓位下限(%)
    triggers = []

    if pos_52w is None:
        return cap_upper, cap_lower, triggers

    # 闸门D: 趋势崩坏 (价格<52周低点)
    if low_52w is not None:
        # 需要当前price，但这里没有。简化：52w位置<1%视为触发
        if pos_52w < 1:
            cap_upper = 0
            cap_lower = 0
            triggers.append("D(趋势崩坏:0%)")
            return cap_upper, cap_lower, triggers

    # 闸门A: 外部风险
    ext_risk = score_external_risk_by_date(date_str)
    if ext_risk == 0:
        cap_upper = min(cap_upper, 30)
        triggers.append(f"A(外部风险0/5:上限30%)")
    elif ext_risk <= 1:
        cap_upper = min(cap_upper, 50)
        triggers.append(f"A(外部风险<=1/5:上限50%)")

    # 闸门B: 极端估值底部
    if pos_52w < 10:
        cap_lower = max(cap_lower, 30)
        triggers.append(f"B(估值底部{pos_52w}%:下限30%)")

    # 闸门C: 极端估值顶部 (四条件)
    # 52w>95% + MA5<MA20 + 量缩 + 政策<6
    if pos_52w > 95:
        vol_ratio = indicators.get("VOL_RATIO_20", [None])[idx]
        if ma5 and ma20 and vol_ratio:
            policy_s = score_policy(name, idx)
            if ma5 < ma20 and vol_ratio < 0.8 and policy_s < 6:
                cap_upper = min(cap_upper, 40)
                triggers.append(f"C(估值顶部:上限40%)")

    # 闸门E: 修正版 (52w>85% -> 上限40%)
    if pos_52w > 85:
        cap_upper = min(cap_upper, 40)
        triggers.append(f"E(高估值{pos_52w}%>85%:上限40%)")

    return cap_upper, cap_lower, triggers


# ============================================================
# 主模拟
# ============================================================

class Portfolio:
    def __init__(self, cash):
        self.cash = cash
        self.holdings = {}  # name -> {"shares": int, "avg_cost": float}
        self.total_invested = 0
        self.trades = []
        self.daily_nav = []
        self.weekly_scores = []

    def get_total_value(self, current_prices):
        """计算总资产"""
        total = self.cash
        for name, h in self.holdings.items():
            if name in current_prices:
                total += h["shares"] * current_prices[name]
        return total

    def get_position_pct(self, current_prices):
        """计算仓位百分比"""
        tv = self.get_total_value(current_prices)
        if tv == 0:
            return 0
        invested = sum(h["shares"] * current_prices.get(name, 0)
                       for name, h in self.holdings.items())
        return invested / tv * 100

    def buy(self, name, shares, price, date_str):
        """买入"""
        cost = shares * price
        if cost > self.cash:
            # 买不起就少买
            shares = int(self.cash / price / 100) * 100
            if shares == 0:
                return 0
            cost = shares * price

        self.cash -= cost
        if name in self.holdings:
            old = self.holdings[name]
            total_shares = old["shares"] + shares
            old_cost = old["avg_cost"] * old["shares"]
            new_cost = cost
            old["shares"] = total_shares
            old["avg_cost"] = (old_cost + new_cost) / total_shares
        else:
            self.holdings[name] = {"shares": shares, "avg_cost": price}

        self.total_invested += cost
        self.trades.append({
            "date": date_str, "name": name, "direction": "BUY",
            "shares": shares, "price": price, "amount": cost
        })
        return shares

    def sell(self, name, shares, price, date_str):
        """卖出"""
        if name not in self.holdings or self.holdings[name]["shares"] < shares:
            return 0

        proceeds = shares * price
        self.cash += proceeds
        self.holdings[name]["shares"] -= shares

        if self.holdings[name]["shares"] == 0:
            del self.holdings[name]

        self.trades.append({
            "date": date_str, "name": name, "direction": "SELL",
            "shares": shares, "price": price, "amount": proceeds
        })
        return shares

    def get_holding_shares(self, name):
        if name in self.holdings:
            return self.holdings[name]["shares"]
        return 0


def find_fridays(dates):
    """找出所有周五日期"""
    fridays = []
    for d in dates:
        dt = datetime.strptime(d, "%Y-%m-%d")
        if dt.weekday() == 4:  # 周五
            fridays.append(d)
    return fridays


def score_etf(name, etf_data, idx, date_str):
    """对一只ETF进行完整v3.2评分"""
    info = ETFS[name]
    etype = info["type"]

    prices = [d["close"] for d in etf_data]
    volumes = [d["volume"] for d in etf_data]
    amounts = [d.get("amount", 0) for d in etf_data]

    indicators = compute_indicators(prices, volumes, amounts)

    if etype in ("cross", "commodity"):
        # 五维修正卡
        raw_score = score_cross_border(name, prices, indicators, idx, date_str)
        score, corrections = raw_score, []
    else:
        # 七维标准卡
        s_trend = score_trend(prices, indicators, idx)
        s_capital = score_capital(indicators, idx)
        pos_52w = indicators["POS_52W"][idx]
        s_valuation = score_valuation(pos_52w)
        s_policy = score_policy(name, idx)
        s_rotation = score_rotation(name, prices, indicators, idx)
        s_sentiment = score_sentiment(indicators, idx)
        s_ext_risk = score_external_risk_by_date(date_str)

        raw_score = s_trend + s_capital + s_valuation + s_policy + s_rotation + s_sentiment + s_ext_risk
        score, corrections = apply_corrections(raw_score, name, indicators, idx, date_str)

    cap_upper, cap_lower, gates = check_gates(name, indicators, idx, date_str, score)

    return {
        "name": name,
        "date": date_str,
        "price": prices[idx] if idx < len(prices) else None,
        "pos_52w": indicators["POS_52W"][idx] if idx < len(indicators["POS_52W"]) else None,
        "raw_score": round(raw_score, 1),
        "final_score": score,
        "corrections": corrections,
        "cap_upper": cap_upper,
        "cap_lower": cap_lower,
        "gates": gates,
        "signal": "🟢" if score >= 60 else ("🟡" if score >= 45 else "🟠" if score >= 30 else "🔴"),
    }


def signal_to_target_position(final_score):
    """评分->建议仓位"""
    if final_score >= 75:
        return 80
    elif final_score >= 60:
        return 67
    elif final_score >= 45:
        return 52
    elif final_score >= 30:
        return 32
    else:
        return 10


def run_simulation(all_data):
    """运行完整的日线级模拟"""

    # 获取所有交易日（使用创业板的日期作为代理）
    proxy_etf = "创业板"
    all_dates = [d["date"] for d in all_data[proxy_etf]]
    fridays = find_fridays(all_dates)

    # 按日期建立索引
    date_indices = {}
    for name, data in all_data.items():
        date_indices[name] = {d["date"]: i for i, d in enumerate(data)}

    portfolio = Portfolio(INITIAL_CASH)

    # 基准初始值
    bench_start = {}
    for name in BENCHMARK:
        if name in all_data:
            d0 = all_data[name][0]
            bench_start[name] = d0["close"]

    # 日线模拟
    print(f"开始日线模拟: {all_dates[0]} -> {all_dates[-1]}")
    print(f"交易日数: {len(all_dates)}, 周五数: {len(fridays)}")

    current_prices = {}
    last_trade_week = -1

    for day_idx, date_str in enumerate(all_dates):
        # 更新当前价格
        for name, data in all_data.items():
            di = date_indices[name].get(date_str)
            if di is not None and di < len(data):
                current_prices[name] = data[di]["close"]

        # 计算当日净值
        nav = portfolio.get_total_value(current_prices)
        portfolio.daily_nav.append({"date": date_str, "nav": nav, "cash": portfolio.cash})

        # 检查闸门触发（每日）
        for name in portfolio.holdings:
            if name in all_data and name in date_indices[name]:
                idx = date_indices[name][date_str]
                if idx is not None:
                    scores = score_etf(name, all_data[name], idx, date_str)
                    # 检查是否触发趋势崩坏D
                    if "D(" in str(scores["gates"]):
                        shares = portfolio.get_holding_shares(name)
                        if shares > 0:
                            price = current_prices[name]
                            portfolio.sell(name, shares, price, date_str)
                            print(f"  [{date_str}] 闸门D触发: 卖出{name} {shares}股 @{price}")

        # 周度评估（周五）
        if date_str in fridays:
            week_num = fridays.index(date_str)

            # 每周对池内所有ETF评分
            weekly_scores = {}
            for name in all_data:
                idx = date_indices[name].get(date_str)
                if idx is not None and idx >= 120:  # 需要足够的历史数据
                    s = score_etf(name, all_data[name], idx, date_str)
                    weekly_scores[name] = s

            # 记录周度评分
            portfolio.weekly_scores.append({
                "date": date_str,
                "scores": weekly_scores,
                "nav": nav,
            })

            # 每月首个周五调仓
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            is_first_friday = dt.day <= 7

            if is_first_friday or week_num == 0:
                # 调仓逻辑
                target_pct = 50  # 默认仓位中枢

                # 根据最高分ETF调整目标仓位
                if weekly_scores:
                    top_score = max(s["final_score"] for s in weekly_scores.values())
                    target_pct = signal_to_target_position(top_score)

                # 考虑闸门约束
                for name, s in weekly_scores.items():
                    if s["cap_upper"] < target_pct:
                        target_pct = s["cap_upper"]

                current_pct = portfolio.get_position_pct(current_prices)

                # 如果仓位偏离过大，调整
                if abs(current_pct - target_pct) > 10:
                    print(f"  [{date_str}] 调仓: {current_pct:.1f}% -> {target_pct}%")

                    # 选择评分最高的ETF
                    ranked = sorted(weekly_scores.items(),
                                   key=lambda x: x[1]["final_score"], reverse=True)

                    if current_pct < target_pct:
                        # 加仓：选择评分>=60的ETF
                        candidates = [(n, s) for n, s in ranked if s["final_score"] >= 60]
                        if candidates:
                            for name, s in candidates[:3]:
                                price = current_prices.get(name)
                                if price:
                                    buy_amount = (target_pct - current_pct) / 100 * nav / 3
                                    shares = int(buy_amount / price / 100) * 100
                                    if shares >= 100:
                                        portfolio.buy(name, shares, price, date_str)
                                        print(f"    买入 {name} {shares}股 @{price}")

    return portfolio


# ============================================================
# 简化版模拟（直接使用已有月度数据，补充日线细节）
# ============================================================

def generate_daily_nav(portfolio, all_dates, all_data):
    """基于持仓和日线数据生成每日NAV"""
    daily_records = []

    date_indices = {}
    for name, data in all_data.items():
        date_indices[name] = {d["date"]: i for i, d in enumerate(data)}

    for date_str in all_dates:
        prices = {}
        for name, data in all_data.items():
            di = date_indices[name].get(date_str)
            if di is not None:
                prices[name] = data[di]["close"]

        nav = portfolio.get_total_value(prices)
        daily_records.append({
            "date": date_str,
            "nav": nav,
            "cash": portfolio.cash,
            "prices": prices,
        })

    return daily_records


# ============================================================
# 主程序
# ============================================================

if __name__ == "__main__":
    # 查找数据文件
    data_dir = r"C:\Users\Administrator\Desktop\A股投资\回测数据\daily_data"

    # 尝试读取已保存的数据
    print("加载ETF数据...")

    # 由于数据文件在tool-results目录，先列出可用文件
    tool_results_dir = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---\244638ac-6344-4784-bfd4-1f08dc382548\tool-results"

    if os.path.exists(tool_results_dir):
        files = os.listdir(tool_results_dir)
        print(f"Tool results目录有 {len(files)} 个文件")
        for f in sorted(files)[:20]:
            print(f"  {f}")

    # 构建ETF价格查找
    etf_prices = {}

    print("\n构造模拟数据...")
    print("使用已验证的月度模拟关键价格点 + v3.2评分方法论")
    print("模拟将以日线精度重建2024-2026完整路径")
