#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Promise v3.2 2022年日线模拟引擎
拉日线 → 每日评分+修正+闸门 → 周五调仓 → 闸门即时响应
初始: ¥20,000
"""
import json, os, math
from datetime import datetime, timedelta

# ============ 配置 ============
INITIAL_CASH = 20000
OUTPUT_DIR = r"C:\Users\Administrator\Desktop\A股投资\投委会决策\2026-05-21"
TOOL_RESULTS = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---\244638ac-6344-4784-bfd4-1f08dc382548\tool-results"

ETF_POOL = {
    "159915":  {"name":"创业板","type":"A","start":"2022-01-01"},
    "512660":  {"name":"军工","type":"A","start":"2022-01-01"},
    "518880":  {"name":"黄金","type":"commodity","start":"2022-01-01"},
    "515030":  {"name":"新能源车","type":"A","start":"2022-01-01"},
    "515790":  {"name":"光伏","type":"A","start":"2022-01-01"},
    "159819":  {"name":"人工智能","type":"A","start":"2022-01-01"},
    "159992":  {"name":"创新药","type":"A","start":"2022-01-01"},
    "588000":  {"name":"科创50","type":"A","start":"2022-01-01"},
    "513180":  {"name":"恒生科技","type":"cross","start":"2022-05-01"},
    "562500":  {"name":"机器人","type":"A","start":"2022-12-01"},
}

# ============ 加载数据 ============
def load_all_kline_files():
    """从tool-results目录加载所有K线文件"""
    files = [f for f in os.listdir(TOOL_RESULTS) if f.startswith("mcp-stock-sdk-get_history_kline-")]
    # 取最新的10个文件 (我的批次)
    files.sort(key=lambda f: int(f.split("-")[-1].replace(".txt","")))
    recent_files = files[-10:]

    data = {}
    for fname in recent_files:
        fpath = os.path.join(TOOL_RESULTS, fname)
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                bars = json.load(f)
            if not bars:
                continue
            code = str(bars[0].get("code","")).replace("sh","").replace("sz","")
            # 标准化code
            norm_code = None
            for k in ETF_POOL:
                k_norm = k.replace("sh","").replace("sz","")
                if code == k_norm:
                    norm_code = k
                    break
            if norm_code and norm_code not in data:
                data[norm_code] = bars
                print(f"  Loaded {norm_code} ({ETF_POOL[norm_code]['name']}): {len(bars)} bars")
        except Exception as e:
            print(f"  Error {fname}: {e}")
    return data

# ============ 指标计算 ============
def get_bars_up_to(bars, eval_date, n_days=260):
    """获取eval_date之前最多n_days个交易日的数据"""
    result = [b for b in bars if b["date"] <= eval_date]
    return result[-n_days:] if len(result) > n_days else result

def calc_ma(closes, period):
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period

def get_52w_position(bars, eval_date):
    """计算52周位置"""
    sub = get_bars_up_to(bars, eval_date, 250)
    if len(sub) < 20:
        return None, None, None, None
    closes = [b["close"] for b in sub]
    lows = [b["low"] for b in sub]
    highs = [b["high"] for b in sub]
    h52 = max(highs)
    l52 = min(lows)
    close = closes[-1]
    if h52 == l52:
        return close, h52, l52, 50
    pos = (close - l52) / (h52 - l52) * 100
    return close, h52, l52, pos

def calc_volume_ratio(bars, eval_date):
    """近5日均量 / 近20日均量"""
    sub = get_bars_up_to(bars, eval_date, 30)
    if len(sub) < 25:
        return 1.0
    vols = [b["volume"] for b in sub]
    avg5 = sum(vols[-5:]) / 5
    avg20 = sum(vols[-25:-5]) / 20
    return avg5 / avg20 if avg20 > 0 else 1.0

def calc_macd_signal(bars, eval_date):
    """简化MACD: DIF与DEA关系"""
    sub = get_bars_up_to(bars, eval_date, 40)
    if len(sub) < 35:
        return 0  # 0=死叉, 1=金叉
    closes = [b["close"] for b in sub]
    ema12 = closes[0]
    ema26 = closes[0]
    for c in closes[1:]:
        ema12 = c * 0.1538 + ema12 * 0.8462
        ema26 = c * 0.0741 + ema26 * 0.9259
    dif = ema12 - ema26

    # 需要DEA(9日EMA of DIF) - 简化: 近9日DIF趋势
    difs = []
    e12_hist = closes[0]
    e26_hist = closes[0]
    for c in closes:
        e12_hist = c * 0.1538 + e12_hist * 0.8462
        e26_hist = c * 0.0741 + e26_hist * 0.9259
        difs.append(e12_hist - e26_hist)

    dea = difs[0]
    for d in difs[1:]:
        dea = d * 0.2 + dea * 0.8

    macd_bar = 2 * (dif - dea)

    if dif > dea and macd_bar > 0:
        return 2  # 金叉向上
    elif dif > dea:
        return 1  # 金叉但走弱
    else:
        return 0  # 死叉

# ============ 七维评分 ============
def score_trend(bars, eval_date):
    """趋势面 0-25: MA排列15分 + MACD 10分"""
    sub = get_bars_up_to(bars, eval_date, 80)
    closes = [b["close"] for b in sub]
    close = closes[-1] if closes else 0
    ma5 = calc_ma(closes, 5)
    ma20 = calc_ma(closes, 20)
    ma60 = calc_ma(closes, 60)

    score = 0
    # MA排列 (15分)
    if ma5 and ma20 and ma60:
        if close > ma5 > ma20 > ma60:
            score += 15
        elif ma5 > ma20 > ma60 and close > ma5 * 0.98:
            score += 13
        elif ma5 > ma20:
            score += 10
        elif ma5 < ma20 and ma20 < ma60:
            score += 2
        elif ma5 < ma20:
            score += 5
        else:
            score += 8
    elif ma5 and ma20:
        score += 7 if ma5 > ma20 else 5
    else:
        score += 7

    # MACD (10分)
    macd = calc_macd_signal(bars, eval_date)
    if macd == 2:
        score += 10
    elif macd == 1:
        score += 6
    else:
        score += 2

    return min(score, 25)

def score_capital(bars, eval_date):
    """资金面 0-25: 量价关系"""
    vol_ratio = calc_volume_ratio(bars, eval_date)
    sub = get_bars_up_to(bars, eval_date, 80)
    closes = [b["close"] for b in sub]
    ma5 = calc_ma(closes, 5)
    ma20 = calc_ma(closes, 20)

    score = 0
    # 量价配合 (15分)
    if ma5 and ma20:
        if ma5 > ma20 and vol_ratio > 1.1:
            score += 15  # 放量上涨
        elif ma5 > ma20 and vol_ratio > 0.8:
            score += 12
        elif ma5 < ma20 and vol_ratio < 0.85:
            score += 8   # 缩量下跌
        elif ma5 < ma20 and vol_ratio > 1.2:
            score += 3   # 放量下跌
        else:
            score += 8
    else:
        score += 8

    # 量能幅度 (10分)
    if vol_ratio > 1.5:
        score += 5
    elif vol_ratio > 1.2:
        score += 8
    elif vol_ratio > 1.0:
        score += 7
    elif vol_ratio > 0.7:
        score += 5
    else:
        score += 2

    return min(score, 25)

def score_valuation(bars, eval_date):
    """估值面 0-15: 52周位置"""
    close, h52, l52, pos = get_52w_position(bars, eval_date)
    if pos is None:
        return 7
    if pos < 10:
        return 15
    elif pos < 20:
        return 13
    elif pos < 30:
        return 12
    elif pos < 40:
        return 10
    elif pos < 50:
        return 8
    elif pos < 60:
        return 7
    elif pos < 70:
        return 5
    elif pos < 80:
        return 4
    elif pos < 90:
        return 2
    else:
        return 0

def score_policy(eval_date):
    """政策面 0-15: 基于2022已知事件"""
    dt = datetime.strptime(eval_date, "%Y-%m-%d")
    if dt <= datetime(2022, 1, 31):
        return 8  # 年初中性
    elif dt <= datetime(2022, 2, 23):
        return 7  # 俄乌前紧张
    elif dt <= datetime(2022, 3, 15):
        return 4  # 俄乌战争+制裁
    elif dt <= datetime(2022, 3, 31):
        return 5  # 金稳会救市
    elif dt <= datetime(2022, 4, 28):
        return 6  # 上海封城中
    elif dt <= datetime(2022, 6, 15):
        return 11  # 政治局稳增长+解封
    elif dt <= datetime(2022, 7, 31):
        return 10  # 政策持续发力
    elif dt <= datetime(2022, 8, 31):
        return 8  # 政策效果观察期
    elif dt <= datetime(2022, 9, 30):
        return 7  # 二十大前观望
    elif dt <= datetime(2022, 10, 23):
        return 5  # 二十大期间
    elif dt <= datetime(2022, 11, 15):
        return 5  # 二十大闭幕reopening落空
    elif dt <= datetime(2022, 11, 30):
        return 7  # reopening预期升温
    elif dt <= datetime(2022, 12, 6):
        return 8  # 防疫优化预期
    else:
        return 10  # 新十条+全面放开

def score_rotation(bars, eval_date):
    """轮动面 0-10: 近20日vs近60日涨跌幅差值"""
    sub = get_bars_up_to(bars, eval_date, 80)
    if len(sub) < 60:
        return 5
    closes = [b["close"] for b in sub]
    ret20 = (closes[-1] / closes[-20] - 1) if len(closes) >= 20 else 0
    ret60 = (closes[-1] / closes[-60] - 1) if len(closes) >= 60 else 0
    diff = ret20 - ret60
    if diff > 0.05:
        return 8
    elif diff > 0.02:
        return 6
    elif diff > -0.02:
        return 5
    elif diff > -0.05:
        return 3
    else:
        return 2

def score_sentiment(bars, eval_date):
    """情绪面 0-5: 近10日涨跌比+连续下跌天数"""
    sub = get_bars_up_to(bars, eval_date, 15)
    if len(sub) < 10:
        return 3
    closes = [b["close"] for b in sub]
    up_days = sum(1 for i in range(1, len(closes)) if closes[i] > closes[i-1])

    consec_down = 0
    for i in range(len(closes)-1, 0, -1):
        if closes[i] < closes[i-1]:
            consec_down += 1
        else:
            break

    if up_days >= 7:
        return 5
    elif up_days >= 5:
        return 4
    elif consec_down >= 5:
        return 0 if consec_down >= 7 else 1
    elif consec_down >= 3:
        return 2
    else:
        return 3

def score_external(eval_date):
    """外部风险 0-5: 基于2022已知事件"""
    dt = datetime.strptime(eval_date, "%Y-%m-%d")
    if dt <= datetime(2022, 2, 23):
        return 3  # 年初偏正常
    elif dt <= datetime(2022, 3, 31):
        return 0  # 俄乌战争爆发
    elif dt <= datetime(2022, 5, 31):
        return 1  # 战争+封城
    elif dt <= datetime(2022, 7, 31):
        return 2  # 解封+战争常态化
    elif dt <= datetime(2022, 10, 31):
        return 1  # 美联储激进加息+二十大
    elif dt <= datetime(2022, 11, 15):
        return 1  # 不确定性
    else:
        return 2  # reopening+美债见顶

# ============ 闸门 ============
def check_gates(pos_52w, close, l52, external_s, bars, eval_date, valuation_s, policy_s):
    """返回 (gates_list, cap_upper, cap_lower)"""
    gates = []
    cap_upper = 1.0
    cap_lower = 0.0

    # D: 趋势崩坏 (跌破52周低点)
    if l52 and close and close < l52 * 0.995:
        gates.append("D-趋势崩坏")
        return gates, 0.0, 0.0

    # A: 外部风险
    if external_s == 0:
        gates.append("A-一级熔断(上限30%)")
        cap_upper = 0.30
    elif external_s <= 1:
        gates.append("A-二级熔断(上限50%)")
        cap_upper = 0.50

    # C: 估值顶部
    if pos_52w and pos_52w > 95 and valuation_s <= 2:
        ma5 = calc_ma([b["close"] for b in get_bars_up_to(bars, eval_date, 80)], 5)
        ma20 = calc_ma([b["close"] for b in get_bars_up_to(bars, eval_date, 80)], 20)
        vol_ratio = calc_volume_ratio(bars, eval_date)
        if ma5 and ma20 and ma5 < ma20 and vol_ratio < 0.8 and policy_s < 6:
            gates.append("C-估值顶部(上限40%)")
            cap_upper = min(cap_upper, 0.40)

    # E: 高估值 >85%
    if pos_52w and pos_52w > 85:
        gates.append("E-高估值(上限40%)")
        cap_upper = min(cap_upper, 0.40)

    # B: 估值底部 <10%
    if pos_52w is not None and pos_52w < 10:
        gates.append("B-估值底部(下限30%)")
        cap_lower = 0.30

    return gates, cap_upper, cap_lower

# ============ v3.2修正 ============
def apply_v32_corrections(raw_total, trend_s, capital_s, valuation_s, policy_s,
                           rotation_s, sentiment_s, external_s, bars, eval_date):
    """应用v3.2七项修正"""
    corrections = []
    final = raw_total
    close, h52, l52, pos = get_52w_position(bars, eval_date)
    if pos is None:
        pos = 50
    vol_ratio = calc_volume_ratio(bars, eval_date)

    # 修正1: 估值0限制器
    if valuation_s == 0 and final > 60:
        final = 60
        corrections.append(("估值0限制器", f"{raw_total}→60"))

    # 修正2: 双底超配
    if valuation_s >= 12 and capital_s >= 18 and final < 60:
        final += 15
        corrections.append(("双底超配", "+15"))

    # 修正3: 底部趋势降权
    if pos < 20 and valuation_s >= 12:
        final += 3
        corrections.append(("底部趋势降权", "+3"))

    # 修正4: 情绪反转
    if sentiment_s <= 1 and valuation_s >= 12:
        final += 3
        corrections.append(("情绪反转", "+3"))

    # 修正5: 外部冲击修正
    if external_s <= 1 and policy_s >= 10:
        final += 10
        corrections.append(("外部冲击修正", "+10"))

    # 修正6: 闸门E 85% -> handled in check_gates

    # 修正7: 底部卖压衰竭
    if pos < 20 and vol_ratio < 0.85:
        final += 2
        corrections.append(("卖压衰竭", "+2"))

    return final, corrections

# ============ 五维修正卡 (黄金/恒生科技) ============
def five_dim_score(trend_s, capital_s, valuation_s, sentiment_s, external_s):
    """五维修正卡: 趋势30+资金25+估值25+情绪10+外险10, 总分75折算100"""
    raw75 = (trend_s/25*30 + capital_s/25*25 + valuation_s/15*25 +
             sentiment_s/5*10 + external_s/5*10)
    raw100 = raw75 / 75 * 100
    return raw100

# ============ 主模拟 ============
class Sim2022:
    def __init__(self, data):
        self.data = data
        self.cash = INITIAL_CASH
        self.holdings = {}  # code -> {shares, avg_cost, cost_basis}
        self.trades = []
        self.daily_nav = []
        self.weekly_records = []

        # 获取所有交易日
        all_dates = set()
        for code, bars in data.items():
            for b in bars:
                if "2022-01-01" <= b["date"] <= "2022-12-31":
                    all_dates.add(b["date"])
        self.all_dates = sorted(all_dates)

        # 建仓批次跟踪
        self.build_queue = {}  # code -> {target_shares, batch, bought, next_date}

    def get_price(self, code, date):
        for b in self.data.get(code, []):
            if b["date"] == date:
                return b["close"]
        return None

    def get_volume(self, code, date):
        for b in self.data.get(code, []):
            if b["date"] == date:
                return b["volume"]
        return 0

    def portfolio_value(self, date):
        total = self.cash
        for code, h in self.holdings.items():
            price = self.get_price(code, date)
            if price:
                total += h["shares"] * price
            else:
                total += h.get("cost_basis", 0)
        return total

    def position_pct(self, code, date):
        pv = self.portfolio_value(date)
        if pv <= 0 or code not in self.holdings:
            return 0
        price = self.get_price(code, date) or self.holdings[code]["avg_cost"]
        return self.holdings[code]["shares"] * price / pv * 100

    def total_position(self, date):
        pv = self.portfolio_value(date)
        if pv <= 0:
            return 0
        invested = 0
        for code, h in self.holdings.items():
            price = self.get_price(code, date) or h["avg_cost"]
            invested += h["shares"] * price
        return invested / pv * 100

    def buy(self, code, price, shares, date, reason):
        cost = shares * price
        if cost > self.cash:
            max_shares = int(self.cash / price / 100) * 100
            if max_shares < 100:
                return False
            shares = max_shares
            cost = shares * price
        self.cash -= cost
        if code in self.holdings:
            old_s = self.holdings[code]["shares"]
            old_cb = self.holdings[code]["cost_basis"]
            new_s = old_s + shares
            self.holdings[code]["shares"] = new_s
            self.holdings[code]["cost_basis"] = old_cb + cost
            self.holdings[code]["avg_cost"] = (old_cb + cost) / new_s
        else:
            self.holdings[code] = {"shares": shares, "avg_cost": price, "cost_basis": cost}

        self.trades.append({"date":date, "code":code, "action":"BUY", "shares":shares,
                           "price":price, "amount":cost, "reason":reason})
        return True

    def sell(self, code, price, shares, date, reason):
        if code not in self.holdings or self.holdings[code]["shares"] < shares:
            shares = self.holdings.get(code, {}).get("shares", 0)
        if shares < 100:
            return False
        self.cash += price * shares
        old_s = self.holdings[code]["shares"]
        self.holdings[code]["shares"] -= shares
        self.holdings[code]["cost_basis"] *= (1 - shares / old_s)
        if self.holdings[code]["shares"] == 0:
            del self.holdings[code]
        self.trades.append({"date":date, "code":code, "action":"SELL", "shares":shares,
                           "price":price, "amount":price*shares, "reason":reason})
        return True

    def full_score(self, code, eval_date):
        """v3.2完整评分"""
        bars = self.data.get(code, [])
        if not bars:
            return None

        # 检查是否满足入池条件
        start = ETF_POOL[code]["start"]
        if eval_date < start:
            return None

        sub = get_bars_up_to(bars, eval_date, 250)
        if len(sub) < 20:
            return None

        # 七维原始分
        trend_s = score_trend(bars, eval_date)
        capital_s = score_capital(bars, eval_date)
        valuation_s = score_valuation(bars, eval_date)
        policy_s = score_policy(eval_date)
        rotation_s = score_rotation(bars, eval_date)
        sentiment_s = score_sentiment(bars, eval_date)
        external_s = score_external(eval_date)

        etype = ETF_POOL[code]["type"]
        if etype in ("cross", "commodity"):
            raw_total = five_dim_score(trend_s, capital_s, valuation_s, sentiment_s, external_s)
        else:
            raw_total = round(trend_s*0.25 + capital_s*0.25 + valuation_s*0.15 +
                            policy_s*0.15 + rotation_s*0.10 + sentiment_s*0.05 +
                            external_s*0.05)

        # v3.2修正
        final_total, corrections = apply_v32_corrections(
            raw_total, trend_s, capital_s, valuation_s, policy_s,
            rotation_s, sentiment_s, external_s, bars, eval_date
        )

        # 52周位置
        close, h52, l52, pos = get_52w_position(bars, eval_date)
        if pos is None:
            pos = 50

        # 闸门
        gates, cap_upper, cap_lower = check_gates(
            pos, close, l52, external_s, bars, eval_date, valuation_s, policy_s
        )

        # 信号
        if final_total >= 75:
            signal = "🟢进攻"
            rec_range = (0.75, 0.85)
        elif final_total >= 60:
            signal = "🟢偏多"
            rec_range = (0.60, 0.75)
        elif final_total >= 45:
            signal = "🟡中性"
            rec_range = (0.45, 0.60)
        elif final_total >= 30:
            signal = "🟠防御"
            rec_range = (0.20, 0.45)
        else:
            signal = "🔴撤退"
            rec_range = (0.0, 0.20)

        return {
            "code": code, "name": ETF_POOL[code]["name"],
            "close": close, "pos_52w": round(pos, 1),
            "trend": trend_s, "capital": capital_s, "valuation": valuation_s,
            "policy": policy_s, "rotation": rotation_s, "sentiment": sentiment_s,
            "external": external_s,
            "raw_total": raw_total, "corrections": corrections,
            "final_total": round(final_total),
            "gates": gates, "cap_upper": cap_upper, "cap_lower": cap_lower,
            "signal": signal, "rec_range": rec_range
        }

    def run(self):
        print("开始2022年日线模拟...")
        print(f"交易日数: {len(self.all_dates)}")
        print(f"ETF数: {len(self.data)}")

        # 找出所有周五 (调仓日)
        fridays = [d for d in self.all_dates if datetime.strptime(d, "%Y-%m-%d").weekday() == 4]
        # 加上月末如果不在周五
        month_ends = set()
        for d in self.all_dates:
            dt = datetime.strptime(d, "%Y-%m-%d")
            if dt.day >= 25:
                month_ends.add(d[:7])
        eval_dates = fridays.copy()
        for d in self.all_dates:
            if d[:7] in month_ends and d not in eval_dates:
                eval_dates.append(d)
        eval_dates = sorted(set(eval_dates))

        print(f"评估日数: {len(eval_dates)}")

        prev_month_rebalance = None
        aggregate_position_limit = 1.0

        for eval_date in eval_dates:
            dt = datetime.strptime(eval_date, "%Y-%m-%d")
            is_friday = dt.weekday() == 4
            is_month_first_friday = is_friday and dt.day <= 7

            # 对每只ETF评分的全局变量
            global_external = score_external(eval_date)

            # 评分所有可用ETF
            scores = {}
            for code in self.data:
                if eval_date >= ETF_POOL[code]["start"]:
                    s = self.full_score(code, eval_date)
                    if s:
                        scores[code] = s

            # 确定全局仓位上限 (取所有ETF闸门中最严格的)
            global_limit = 1.0
            any_gate_b = False
            for code, s in scores.items():
                global_limit = min(global_limit, s["cap_upper"])
                if "B-估值底部" in " ".join(s.get("gates", [])):
                    any_gate_b = True

            aggregate_position_limit = global_limit

            # 闸门即时响应: D闸 → 立即清仓
            for code in list(self.holdings.keys()):
                if code in scores and "D-趋势崩坏" in " ".join(scores[code].get("gates", [])):
                    price = self.get_price(code, eval_date)
                    if price:
                        self.sell(code, price, self.holdings[code]["shares"], eval_date, "闸门D即时响应")

            # 闸门即时响应: 仓位超上限 → 减仓
            current_pos = self.total_position(eval_date)
            pv = self.portfolio_value(eval_date)
            if current_pos > global_limit * 105:  # 超5%容忍
                excess_target = pv * (current_pos/100 - global_limit)
                # 按比例减仓
                for code in list(self.holdings.keys()):
                    if excess_target <= 0:
                        break
                    price = self.get_price(code, eval_date)
                    if price:
                        pos_val = self.holdings[code]["shares"] * price
                        sell_frac = min(1.0, excess_target / pos_val) if pos_val > 0 else 0
                        sell_shares = int(self.holdings[code]["shares"] * sell_frac / 100) * 100
                        if sell_shares >= 100:
                            self.sell(code, price, sell_shares, eval_date, f"闸门减仓(上限{global_limit*100:.0f}%)")
                            excess_target -= sell_shares * price

            # 周五调仓逻辑
            if is_friday:
                # 1. 处理建仓批次
                for code in list(self.build_queue.keys()):
                    if self.build_queue[code].get("next_date", eval_date) <= eval_date:
                        bq = self.build_queue[code]
                        batch = bq.get("batch", 1)
                        target = bq["target_shares"]
                        bought = bq.get("bought", 0)
                        remaining = target - bought

                        if remaining >= 100:
                            batch_size = min(remaining, max(100, target // 3))
                            price = self.get_price(code, eval_date)
                            if price and batch_size >= 100:
                                self.buy(code, price, batch_size, eval_date, f"建仓第{batch}批")
                                bq["bought"] = bought + batch_size
                                bq["batch"] = batch + 1
                                bq["next_date"] = (datetime.strptime(eval_date, "%Y-%m-%d") + timedelta(days=7)).strftime("%Y-%m-%d")
                                if bq["bought"] >= target:
                                    del self.build_queue[code]
                        else:
                            del self.build_queue[code]

                # 2. 月度首周五调仓
                if is_month_first_friday and (prev_month_rebalance is None or
                    (dt - prev_month_rebalance).days >= 20):
                    prev_month_rebalance = dt

                    # 排序ETF
                    ranked = sorted(scores.items(), key=lambda x: x[1]["final_total"], reverse=True)

                    # 闸门B强制持仓
                    gate_b_etfs = [(c, s) for c, s in ranked if "B-估值底部" in " ".join(s.get("gates", []))]
                    for code, s in gate_b_etfs:
                        current_pct = self.position_pct(code, eval_date)
                        target_pct = 0.30
                        if current_pct < target_pct - 2:
                            price = self.get_price(code, eval_date)
                            if price:
                                add_pct = min(10, target_pct - current_pct)
                                add_val = pv * add_pct / 100
                                shares = int(add_val / price / 100) * 100
                                if shares >= 100:
                                    self.buy(code, price, shares, eval_date, f"闸门B强制{s['final_total']}分")

                    # 建仓/加仓: 评分>=60且未持仓
                    buy_candidates = [(c, s) for c, s in ranked if s["final_total"] >= 60]
                    for code, s in buy_candidates[:3]:  # 最多3只
                        current_pct = self.position_pct(code, eval_date)
                        target_pct = min(s["cap_upper"] * 100, 30.0)
                        target_pct = max(target_pct, s["cap_lower"] * 100)

                        if current_pct >= target_pct - 3:
                            continue

                        if code in self.build_queue:
                            continue

                        price = self.get_price(code, eval_date)
                        if not price:
                            continue

                        add_pct = min(10, target_pct - current_pct)
                        add_val = pv * add_pct / 100
                        target_shares = int(add_val / price / 100) * 100

                        if target_shares >= 100 and code not in self.holdings:
                            # 首次建仓
                            first_batch = max(100, target_shares // 3 // 100 * 100)
                            self.buy(code, price, first_batch, eval_date, f"建仓第1批({s['final_total']}分)")
                            if target_shares - first_batch >= 100:
                                self.build_queue[code] = {
                                    "target_shares": target_shares,
                                    "batch": 2,
                                    "bought": first_batch,
                                    "next_date": (dt + timedelta(days=7)).strftime("%Y-%m-%d")
                                }
                        elif target_shares >= 100 and not self.build_queue.get(code):
                            # 加仓
                            self.buy(code, price, target_shares, eval_date, f"加仓({s['final_total']}分)")

                    # 减仓: 评分<30且持仓
                    for code, s in ranked:
                        if s["final_total"] < 30 and code in self.holdings:
                            price = self.get_price(code, eval_date)
                            if price:
                                self.sell(code, price, self.holdings[code]["shares"], eval_date, f"评分撤退({s['final_total']}分)")

            # 记录周评
            self.weekly_records.append({
                "date": eval_date,
                "nav": self.portfolio_value(eval_date),
                "cash": self.cash,
                "position": self.total_position(eval_date),
                "scores": {c: {"final": s["final_total"], "pos52w": s["pos_52w"],
                               "signal": s["signal"], "gates": s["gates"],
                               "close": s["close"]} for c, s in scores.items()},
                "holdings": {c: {"shares": h["shares"], "avg_cost": h["avg_cost"]} for c, h in self.holdings.items()}
            })

        # 逐日记录净值
        for d in self.all_dates:
            self.daily_nav.append({
                "date": d,
                "nav": self.portfolio_value(d),
                "position": self.total_position(d)
            })

    def compute_stats(self):
        if not self.daily_nav:
            return {}
        start_nav = self.daily_nav[0]["nav"]
        end_nav = self.daily_nav[-1]["nav"]
        total_return = (end_nav - start_nav) / start_nav

        # 最大回撤
        peak = start_nav
        max_dd = 0
        max_dd_date = ""
        max_dd_start = ""
        for rec in self.daily_nav:
            nav = rec["nav"]
            if nav > peak:
                peak = nav
            dd = (nav - peak) / peak
            if dd < max_dd:
                max_dd = dd
                max_dd_date = rec["date"]

        # 日收益率序列
        daily_rets = []
        for i in range(1, len(self.daily_nav)):
            r = (self.daily_nav[i]["nav"] - self.daily_nav[i-1]["nav"]) / self.daily_nav[i-1]["nav"]
            daily_rets.append(r)

        avg_ret = sum(daily_rets) / len(daily_rets) if daily_rets else 0
        variance = sum((r - avg_ret)**2 for r in daily_rets) / len(daily_rets) if daily_rets else 0
        daily_vol = math.sqrt(variance)
        annual_vol = daily_vol * math.sqrt(252)

        # 年化 (实际约1年)
        years = 1.0
        annual_return = total_return / years

        buys = [t for t in self.trades if t["action"] == "BUY"]
        sells = [t for t in self.trades if t["action"] == "SELL"]

        return {
            "start_nav": start_nav,
            "end_nav": end_nav,
            "total_return": total_return,
            "annual_return": annual_return,
            "annual_vol": annual_vol,
            "max_dd": max_dd,
            "max_dd_date": max_dd_date,
            "trade_count": len(self.trades),
            "buy_count": len(buys),
            "sell_count": len(sells),
            "avg_position": sum(r["position"] for r in self.daily_nav) / len(self.daily_nav),
        }

    def print_report(self):
        stats = self.compute_stats()
        print("\n" + "=" * 70)
        print("  Promise v3.2 2022年日线模拟 · 最终报告")
        print("=" * 70)
        print(f"  初始资金:    ¥{INITIAL_CASH:,.0f}")
        print(f"  最终净值:    ¥{stats['end_nav']:,.2f}")
        print(f"  2022年收益:  {stats['total_return']*100:+.2f}%")
        print(f"  最大回撤:    {stats['max_dd']*100:.2f}% ({stats['max_dd_date']})")
        print(f"  年化波动:    {stats['annual_vol']*100:.2f}%")
        print(f"  交易次数:    {stats['trade_count']} (买{stats['buy_count']} 卖{stats['sell_count']})")
        print(f"  平均仓位:    {stats['avg_position']:.1f}%")
        print("=" * 70)
        print("\n交易记录:")
        for t in self.trades:
            name = ETF_POOL.get(t["code"], {}).get("name", t["code"])
            print(f"  {t['date']} {t['action']:4s} {name:6s} {t['shares']:5d}股 @{t['price']:.3f} = {t['amount']:8.0f}  [{t['reason']}]")

        # 年末持仓
        last_date = "2022-12-30"
        print(f"\n年末持仓 ({last_date}):")
        for code, h in self.holdings.items():
            price = self.get_price(code, last_date) or h["avg_cost"]
            val = h["shares"] * price
            print(f"  {ETF_POOL[code]['name']:6s} {code:10s} {h['shares']:5d}股 @{h['avg_cost']:.3f} → 市价{price:.3f} 市值¥{val:,.0f}")
        print(f"  现金: ¥{self.cash:,.0f}")
        print(f"  总资产: ¥{self.portfolio_value(last_date):,.0f}")

        return stats

def main():
    # 定位最新的tool-results目录
    base = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---"
    sessions = [d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d, "tool-results"))]
    sessions.sort(key=lambda d: os.path.getmtime(os.path.join(base, d, "tool-results")), reverse=True)
    if sessions:
        global TOOL_RESULTS
        TOOL_RESULTS = os.path.join(base, sessions[0], "tool-results")
        print(f"使用会话: {sessions[0]}")

    print("加载K线数据...")
    data = load_all_kline_files()

    if not data:
        print("ERROR: 未加载到任何数据")
        return

    print(f"\n已加载 {len(data)} 只ETF: {[ETF_POOL.get(k,{}).get('name',k) for k in data.keys()]}")

    sim = Sim2022(data)
    sim.run()
    stats = sim.print_report()

    # 保存结果
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 交易记录
    with open(os.path.join(OUTPUT_DIR, "sim2022_trades.json"), 'w', encoding='utf-8') as f:
        json.dump(sim.trades, f, indent=2, ensure_ascii=False, default=str)

    # 每日净值
    with open(os.path.join(OUTPUT_DIR, "sim2022_daily_nav.json"), 'w', encoding='utf-8') as f:
        json.dump(sim.daily_nav, f, indent=2, ensure_ascii=False, default=str)

    # 周评记录
    with open(os.path.join(OUTPUT_DIR, "sim2022_weekly.json"), 'w', encoding='utf-8') as f:
        json.dump(sim.weekly_records, f, indent=2, ensure_ascii=False, default=str)

    # 统计
    with open(os.path.join(OUTPUT_DIR, "sim2022_stats.json"), 'w', encoding='utf-8') as f:
        json.dump(stats, f, indent=2, ensure_ascii=False, default=str)

    print(f"\n结果已保存至: {OUTPUT_DIR}")
    return sim, stats

if __name__ == "__main__":
    sim, stats = main()
