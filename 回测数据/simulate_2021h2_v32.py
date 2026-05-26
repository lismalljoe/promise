#!/usr/bin/env python3
"""
Promise v3.2 · 2021年7-12月 日线模拟
======================================
8只ETF: 创业板(159915)、军工(512660)、黄金(518880)、新能源车(515030)、
        创新药(159992)、人工智能(159819-9月)、科创50(588000-11月)、光伏(515790-12月)
规则: 周五调仓, 建仓3批≥5日间隔, 单只≤30%, 月度调仓≤2次, 初始¥20,000
"""
import json, os, math, glob
from datetime import datetime, timedelta
from collections import defaultdict

# ============================================================
# 配置
# ============================================================
INITIAL_CAPITAL = 20000.0
SINGLE_ETF_CAP = 0.30
TRADING_COST = 0.0005
POSITION_CENTER = 0.50  # 仓位中枢50%

ETF_DEFS = {
    "159915": {"name": "创业板",   "type": "A", "available": "2021-07-01"},
    "512660": {"name": "军工",     "type": "A", "available": "2021-07-01"},
    "518880": {"name": "黄金",     "type": "nonA", "available": "2021-07-01"},
    "515030": {"name": "新能源车", "type": "A", "available": "2021-07-01"},
    "159992": {"name": "创新药",   "type": "A", "available": "2021-07-01"},
    "159819": {"name": "人工智能", "type": "A", "available": "2021-09-01"},
    "588000": {"name": "科创50",   "type": "A", "available": "2021-11-01"},
    "515790": {"name": "光伏",     "type": "A", "available": "2021-12-01"},
}

OUTPUT_PATH = r"C:\Users\Administrator\Desktop\A股投资\投委会决策\2026-05-21\日线模拟_2021H2.md"
START_DATE = "2021-07-01"
END_DATE = "2021-12-31"

DATA_DIR = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---\244638ac-6344-4784-bfd4-1f08dc382548\tool-results"

# ============================================================
# 1. 数据加载
# ============================================================

def load_etf_data():
    """自动从tool-results目录扫描并加载ETF数据"""
    etf_data = {}

    for code in ETF_DEFS:
        # Try to find files that mention this code
        for fname in os.listdir(DATA_DIR):
            fpath = os.path.join(DATA_DIR, fname)
            if not fname.endswith('.txt'):
                continue
            if code in fname:
                # Already mapped from H1
                pass

        # Scan all files and try to match
        for fname in sorted(os.listdir(DATA_DIR)):
            fpath = os.path.join(DATA_DIR, fname)
            if not fname.endswith('.txt') or not fname.startswith('mcp-'):
                continue

            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    raw = json.load(f)
                    if not isinstance(raw, list) or len(raw) == 0:
                        continue

                    # Check first entry for code match
                    first = raw[0]
                    entry_code = first.get('code', '')
                    if entry_code == code or entry_code == f"sh{code}" or entry_code == f"sz{code}":
                        # Found matching data
                        data = []
                        for row in raw:
                            d = row.get('date', '')[:10]
                            if START_DATE <= d <= END_DATE:
                                data.append({
                                    'date': d,
                                    'open': float(row.get('open', 0)),
                                    'close': float(row.get('close', 0)),
                                    'high': float(row.get('high', 0)),
                                    'low': float(row.get('low', 0)),
                                    'volume': float(row.get('volume', 0)),
                                    'amount': float(row.get('amount', 0)),
                                })

                        if data:
                            data.sort(key=lambda x: x['date'])
                            etf_data[code] = data
                            print(f"  [{code}] {ETF_DEFS[code]['name']}: {len(data)}条 {data[0]['date']}~{data[-1]['date']}")
                        break
            except Exception as e:
                continue

    return etf_data

def load_history_data(code):
    """从工具结果加载完整历史数据（含2020年用于指标计算）"""
    etf_data_all = {}

    for fname in sorted(os.listdir(DATA_DIR)):
        fpath = os.path.join(DATA_DIR, fname)
        if not fname.endswith('.txt') or not fname.startswith('mcp-'):
            continue

        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                raw = json.load(f)
                if not isinstance(raw, list) or len(raw) == 0:
                    continue

                first = raw[0]
                entry_code = first.get('code', '')

                for c in ETF_DEFS:
                    if entry_code == c or entry_code == f"sh{c}" or entry_code == f"sz{c}":
                        data = []
                        for row in raw:
                            d = row.get('date', '')[:10]
                            if "2020-07-01" <= d <= END_DATE:
                                data.append({
                                    'date': d,
                                    'open': float(row.get('open', 0)),
                                    'close': float(row.get('close', 0)),
                                    'high': float(row.get('high', 0)),
                                    'low': float(row.get('low', 0)),
                                    'volume': float(row.get('volume', 0)),
                                    'amount': float(row.get('amount', 0)),
                                })

                        if data:
                            data.sort(key=lambda x: x['date'])
                            etf_data_all[c] = data
                        break
        except Exception:
            continue

    return etf_data_all

# ============================================================
# 2. 指标计算
# ============================================================

def calc_ma(values, n):
    if len(values) < n:
        return None
    return sum(values[-n:]) / n

def calc_ema(values, period):
    """从第一个有效值开始计算EMA"""
    result = []
    multiplier = 2.0 / (period + 1.0)
    for i in range(len(values)):
        if values[i] is None:
            result.append(None)
        elif i == 0:
            result.append(values[i])
        elif result[i-1] is None:
            result.append(values[i])
        else:
            result.append(values[i] * multiplier + result[i-1] * (1 - multiplier))
    return result

def compute_indicators(data):
    """计算所有技术指标"""
    result = []
    closes, highs, lows, volumes, amounts = [], [], [], [], []

    for i, row in enumerate(data):
        closes.append(row['close'])
        highs.append(row['high'])
        lows.append(row['low'])
        volumes.append(row['volume'])
        amounts.append(row.get('amount', 0))

        # MA
        ma5 = calc_ma(closes, 5)
        ma10 = calc_ma(closes, 10)
        ma20 = calc_ma(closes, 20)
        ma60 = calc_ma(closes, 60)
        ma120 = calc_ma(closes, 120)
        ma250 = calc_ma(closes, 250)

        # 52周位置（约250个交易日）
        lb = min(250, len(closes))
        h52 = max(highs[-lb:]) if lb > 0 else row['high']
        l52 = min(lows[-lb:]) if lb > 0 else row['low']
        pos_52w = (closes[-1] - l52) / (h52 - l52) * 100 if h52 != l52 else 50

        # MACD (12,26,9)
        # Will compute after loop

        # KDJ (9,3,3)
        if i < 8:
            k_val, d_val, j_val = None, None, None
        else:
            h9 = max(highs[i-8:i+1])
            l9 = min(lows[i-8:i+1])
            rsv = (closes[-1] - l9) / (h9 - l9) * 100 if h9 != l9 else 50

            if i == 8:
                k_val = 50.0
                d_val = 50.0
            else:
                prev_k = result[-1].get('kdj_k')
                prev_d = result[-1].get('kdj_d')
                if prev_k is None: prev_k = 50
                if prev_d is None: prev_d = 50
                k_val = 2/3 * prev_k + 1/3 * rsv
                d_val = 2/3 * prev_d + 1/3 * k_val
            j_val = 3 * k_val - 2 * d_val

        # 量比（近20日均量）
        if i >= 19:
            vol_ma20 = sum(volumes[i-19:i+1]) / 20
            vol_ratio = volumes[-1] / vol_ma20 if vol_ma20 > 0 else 1.0
        else:
            vol_ratio = 1.0

        # 成交量趋势（近4周vs前4周）
        if i >= 39:
            recent_vol = sum(volumes[i-19:i+1])
            prior_vol = sum(volumes[i-39:i-19])
            vol_4w_trend = recent_vol / prior_vol if prior_vol > 0 else 1.0
        else:
            vol_4w_trend = 1.0

        # 20日涨跌幅
        if i >= 19:
            ret_20d = (closes[-1] - closes[-20]) / closes[-20] * 100
        else:
            ret_20d = 0

        result.append({
            **row,
            'ma5': ma5, 'ma10': ma10, 'ma20': ma20, 'ma60': ma60,
            'ma120': ma120, 'ma250': ma250,
            'pos_52w': pos_52w, 'high_52w': h52, 'low_52w': l52,
            'kdj_k': k_val, 'kdj_d': d_val, 'kdj_j': j_val,
            'vol_ratio': vol_ratio, 'vol_4w_trend': vol_4w_trend,
            'ret_20d': ret_20d,
        })

    # Compute MACD
    close_vals = [d['close'] for d in result]
    ema12 = calc_ema(close_vals, 12)
    ema26 = calc_ema(close_vals, 26)
    dif = []
    for i in range(len(close_vals)):
        if ema12[i] is not None and ema26[i] is not None:
            dif.append(ema12[i] - ema26[i])
        else:
            dif.append(None)
    dea = calc_ema(dif, 9)

    for i in range(len(result)):
        if dif[i] is not None and dea[i] is not None:
            result[i]['macd_dif'] = dif[i]
            result[i]['macd_dea'] = dea[i]
            result[i]['macd_hist'] = 2 * (dif[i] - dea[i])
        else:
            result[i]['macd_dif'] = None
            result[i]['macd_dea'] = None
            result[i]['macd_hist'] = None

    return result

# ============================================================
# 3. v3.2 七维评分 (2021H2背景)
# ============================================================

def score_trend(ind):
    """趋势面 (满分25)"""
    ma5, ma10, ma20, ma60 = ind.get('ma5'), ind.get('ma10'), ind.get('ma20'), ind.get('ma60')
    close = ind['close']

    if ma5 is None or ma20 is None:
        return 12

    score = 0

    # MA排列
    if ma60 and ma5 and ma10 and ma20:
        if ma5 > ma10 > ma20 > ma60:
            score += 8
        elif ma5 < ma10 < ma20 < ma60:
            score += 2
        elif ma5 > ma20 > ma60:
            score += 6
        elif ma5 > ma20:
            score += 5
        elif ma5 < ma20 and ma5 > ma60:
            score += 3
        else:
            score += 1
    elif ma5 > ma10 > ma20:
        score += 7
    elif ma5 > ma20:
        score += 4
    else:
        score += 2

    # MACD方向
    dif = ind.get('macd_dif')
    dea = ind.get('macd_dea')
    if dif is not None and dea is not None:
        if dif > dea and dif > 0:
            score += 7
        elif dif > dea:
            score += 5
        elif dif > 0:
            score += 3
        else:
            score += 1

    # 价格 vs MA20
    if ma20:
        if close > ma20 * 1.05:
            score += 5
        elif close > ma20:
            score += 3
        else:
            score += 1

    # KDJ
    k = ind.get('kdj_k')
    d = ind.get('kdj_d')
    if k is not None and d is not None:
        if k > d and 20 < k < 80:
            score += 5
        elif k > d:
            score += 3
        else:
            score += 1

    return min(25, max(0, score))

def score_capital(ind):
    """资金面 (满分25)"""
    vr = ind.get('vol_ratio', 1.0)
    vt = ind.get('vol_4w_trend', 1.0)

    score = 10
    if vr > 1.5: score += 8
    elif vr > 1.2: score += 5
    elif vr > 0.8: score += 3
    elif vr > 0.5: score += 1

    if vt > 1.3: score += 7
    elif vt > 1.1: score += 4
    elif vt > 0.9: score += 2

    return min(25, max(0, score))

def score_valuation(pos_52w):
    """估值面 (满分15)"""
    if pos_52w is None: return 7
    if pos_52w < 10: return 14
    elif pos_52w < 20: return 12
    elif pos_52w < 30: return 10
    elif pos_52w < 40: return 8
    elif pos_52w < 60: return 6
    elif pos_52w < 80: return 4
    elif pos_52w < 90: return 2
    else: return 0

def score_policy_2021h2(date_str, etf_name):
    """政策面 (满分15) - 2021H2时代背景"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month

    # 2021H2政策背景:
    # 7月: 教育双减冲击市场情绪，但新能源产业链政策持续加码
    # 7-8月: 科技反垄断继续，医药集采扩大
    # 8-10月: 双碳政策（碳中和/碳达峰）全面铺开，新能源最受益
    # 9-10月: 拉闸限电事件，但也催生新能源加速
    # 11-12月: 中央经济工作会议（稳增长），货币边际宽松信号

    if etf_name == "创业板":
        return 11  # 科技成长主阵地，持续受益
    elif etf_name == "军工":
        return 13  # 全年国防预算稳定+建军百年目标
    elif etf_name == "黄金":
        return 9   # 通胀预期+美元走弱
    elif etf_name == "新能源车":
        return 14  # 双碳最核心受益板块
    elif etf_name == "创新药":
        if m <= 8: return 8  # 集采压力
        else: return 9  # 医保谈判预期改善
    elif etf_name == "人工智能":
        if m >= 9: return 12  # 9月后政策支持加码
        else: return 10
    elif etf_name == "科创50":
        if m >= 11: return 12  # 硬科技政策支持
        else: return 10
    elif etf_name == "光伏":
        if m >= 12: return 13  # 双碳+分布式光伏政策
        else: return 10
    return 10

def score_rotation(ind, all_indicators=None):
    """轮动面 (满分10) - 近20日相对强度"""
    ret_20d = ind.get('ret_20d', 0)
    if ret_20d > 10: return 9
    elif ret_20d > 5: return 7
    elif ret_20d > 0: return 6
    elif ret_20d > -5: return 4
    elif ret_20d > -10: return 2
    else: return 1

def score_sentiment(ind, date_str):
    """情绪面 (满分5)"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month
    vr = ind.get('vol_ratio', 1.0)

    # 2021H2情绪节奏:
    # 7月: 教育双减恐慌 -> 1
    # 8-9月: 修复反弹 -> 3
    # 10月: 拉闸限电担忧 -> 2
    # 11月: 政策暖风 -> 3
    # 12月: 年末震荡 -> 3

    vr_score = 3
    if vr > 1.5: vr_score = 5
    elif vr > 1.2: vr_score = 4
    elif vr > 0.8: vr_score = 3
    elif vr > 0.5: vr_score = 2
    else: vr_score = 1

    if m == 7:
        macro = 1
    elif m == 8:
        macro = 2
    elif m == 9:
        macro = 3
    elif m == 10:
        macro = 2
    else:
        macro = 3

    return round((vr_score + macro) / 2)

def score_external_risk_2021h2(date_str):
    """外部风险 (满分5) - 2021H2"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    m = d.month

    # 2021H2: 美联储Taper预期->11月落地
    # 7-8月: Delta变异冲击 -> 风险偏高
    # 9-10月: Taper预期升温 -> 中等风险
    # 11月: Taper正式宣布 -> 短期冲击
    # 12月: 市场消化 -> 风险回落

    if m == 7:
        return 3  # Delta+教育双减
    elif m == 8:
        return 2  # 监管风暴
    elif m <= 10:
        return 3  # Taper预期
    elif m == 11:
        return 3  # Taper落地
    else:
        return 4  # 风险消化

# ============================================================
# 4. v3.2修正 + 闸门
# ============================================================

def apply_corrections(sc):
    """v3.2七项修正"""
    total = sc['total']
    pos = sc['pos_52w']
    # 从子分获取
    val_raw = sc.get('valuation', 7)
    fund_raw = sc.get('capital', 10)
    policy = sc.get('policy', 10)
    sentiment_s = sc.get('sentiment', 3)
    external_s = sc.get('external', 4)
    vr = sc.get('vol_ratio', 1.0)

    corrections = []
    bonus = 0

    # 修正1: 估值0限制器
    if pos > 90 and total > 60:
        excess = total - 60
        bonus -= excess
        corrections.append(f"估值0限制:{total:.0f}→60")

    # 修正2: 双底超配 (估值>=12 + 资金>=18 + 总分<60 -> +15)
    # 估值>=12 对应 pos_52w < 20
    if pos < 20 and fund_raw >= 18 and (total + bonus) < 60:
        bonus += 15
        corrections.append("双底超配+15")

    # 修正3: 底部趋势降权 (pos<20 + 估值>=12 -> +6)
    if pos < 20 and val_raw >= 12:
        bonus += 6
        corrections.append("底部趋势降权+6")

    # 修正4: 情绪反转 (情绪<=1 + 估值>=12 -> +3)
    if sentiment_s <= 1 and val_raw >= 12:
        bonus += 3
        corrections.append("情绪反转+3")

    # 修正5: 外部冲击修正 (外部<=2 + 政策>=10 -> +10)
    if external_s <= 2 and policy >= 10:
        bonus += 10
        corrections.append("外部冲击修正+10")

    # 修正7: 底部卖压衰竭 (pos<20 + 量比<0.85 -> +8)
    if pos < 20 and vr < 0.85:
        bonus += 8
        corrections.append("卖压衰竭+8")

    final = max(5, min(100, total + bonus))
    sc['corrections'] = corrections
    sc['final_total'] = round(final, 1)
    return sc

def check_gates(sc):
    """五道闸门"""
    pos = sc['pos_52w']
    external = sc.get('external', 4)
    close = sc['close']
    low52 = sc.get('low_52w', 0)
    ma5 = sc.get('ma5')
    ma20 = sc.get('ma20')
    policy = sc.get('policy', 10)
    vr = sc.get('vol_ratio', 1.0)

    gates = {}
    cap = 1.0
    min_pos = 0.0

    # A: 外部风险
    if external <= 1: cap, gates['A'] = min(cap, 0.30), '上限30%'
    elif external <= 2: cap, gates['A'] = min(cap, 0.50), '上限50%'

    # B: 估值底部 (52w<10% -> 下限30%)
    if pos < 10: min_pos, gates['B'] = max(min_pos, 0.30), '下限30%'

    # C: 估值顶部 (pos>95 + MA死叉 + 缩量 + 政策弱)
    if pos > 95 and ma5 and ma20 and ma5 < ma20 and vr < 0.8 and policy < 6:
        cap, gates['C'] = min(cap, 0.40), '上限40%'

    # D: 趋势崩坏
    if low52 > 0 and close < low52 * 0.99:
        cap, gates['D'] = 0.0, '空仓!'

    # E: 高估值限制 (pos>85 -> 上限40%)
    if pos > 85: cap, gates['E'] = min(cap, 0.40), '上限40%'

    sc['gates'] = gates
    sc['gate_cap'] = cap
    sc['gate_min_pos'] = min_pos
    return sc

def score_etf(code, ind, date_str):
    """完整评分"""
    ed = ETF_DEFS[code]
    name = ed['name']
    etype = ed['type']

    pos_52w = ind.get('pos_52w', 50)

    # 趋势面
    trend = score_trend(ind)
    # 资金面
    capital = score_capital(ind)
    # 估值面
    valuation = score_valuation(pos_52w)
    # 政策面
    policy = score_policy_2021h2(date_str, name)
    # 轮动面
    rotation = score_rotation(ind)
    # 情绪面
    sentiment = score_sentiment(ind, date_str)
    # 外部风险
    external = score_external_risk_2021h2(date_str)

    if etype == 'nonA':
        # 黄金五维修正卡：趋势30%+资金25%+估值25%+情绪10%+外部10%
        total = trend * 30/25 + capital + valuation * 25/15 + sentiment * 10/5 + external * 10/5
        total = total * 100 / 75  # 折算100
    else:
        total = trend + capital + valuation + policy + rotation + sentiment + external

    sc = {
        'code': code, 'name': name, 'date': date_str,
        'trend': trend, 'capital': capital, 'valuation': valuation,
        'policy': policy, 'rotation': rotation, 'sentiment': sentiment,
        'external': external, 'total': round(total, 1),
        'pos_52w': pos_52w, 'vol_ratio': ind.get('vol_ratio', 1.0),
        'close': ind['close'], 'ma5': ind.get('ma5'), 'ma20': ind.get('ma20'),
        'ma60': ind.get('ma60'), 'low_52w': ind.get('low_52w', 0),
        'high_52w': ind.get('high_52w', 999999),
    }

    # 修正和闸门只对A股ETF
    if etype == 'A':
        sc = apply_corrections(sc)
    else:
        sc['final_total'] = sc['total']
        sc['corrections'] = []

    sc = check_gates(sc)
    return sc

# ============================================================
# 5. 调仓决策
# ============================================================

def get_target_pct(sc, current_pct=0):
    """评分->目标仓位百分比"""
    fs = sc['final_total']
    cap = sc['gate_cap']
    min_pos = sc['gate_min_pos']

    if 'D' in sc.get('gates', {}):
        return 0

    if fs >= 75: tp = 0.80
    elif fs >= 60: tp = 0.65
    elif fs >= 45: tp = 0.50
    elif fs >= 30: tp = 0.30
    else: tp = 0.10

    tp = min(tp, cap, SINGLE_ETF_CAP)
    tp = max(tp, min_pos)
    return tp

# ============================================================
# 6. 主模拟
# ============================================================

class Portfolio:
    def __init__(self):
        self.cash = INITIAL_CAPITAL
        self.holdings = {}  # code -> {'shares': int, 'cost': float}
        self.batch_dates = {}  # code -> [dates of batch buys]
        self.trades = []
        self.nav_history = []
        self.monthly_trade_count = {}  # '2021-07' -> count

    def get_nav(self, prices):
        nav = self.cash
        for code, h in self.holdings.items():
            if code in prices:
                nav += h['shares'] * prices[code] * 100
        return nav

    def get_position_pct(self, prices):
        nav = self.get_nav(prices)
        if nav == 0: return 0
        invested = sum(h['shares'] * prices.get(code, 0) * 100
                       for code, h in self.holdings.items())
        return invested / nav * 100

    def buy(self, code, shares, price, date_str, reason=""):
        if shares <= 0: return 0
        cost = shares * price * 100 * (1 + TRADING_COST)
        if cost > self.cash:
            max_shares = int(self.cash / (price * 100 * (1 + TRADING_COST)))
            shares = max_shares
            if shares <= 0: return 0
            cost = shares * price * 100 * (1 + TRADING_COST)

        self.cash -= cost
        if code in self.holdings:
            old_s = self.holdings[code]['shares']
            old_c = self.holdings[code]['cost']
            ns = old_s + shares
            self.holdings[code] = {
                'shares': ns,
                'cost': (old_c * old_s + price * shares) / ns
            }
        else:
            self.holdings[code] = {'shares': shares, 'cost': price}

        # Record batch date
        if code not in self.batch_dates:
            self.batch_dates[code] = []
        self.batch_dates[code].append(date_str)

        # Count monthly trades
        month_key = date_str[:7]
        self.monthly_trade_count[month_key] = self.monthly_trade_count.get(month_key, 0) + 1

        self.trades.append({
            'date': date_str, 'code': code, 'name': ETF_DEFS[code]['name'],
            'action': 'BUY', 'shares': shares, 'price': price,
            'amount': cost, 'reason': reason
        })
        return shares

    def sell(self, code, shares, price, date_str, reason=""):
        if code not in self.holdings: return 0
        ss = min(shares, self.holdings[code]['shares'])
        if ss <= 0: return 0

        proceeds = ss * price * 100 * (1 - TRADING_COST)
        self.cash += proceeds
        self.holdings[code]['shares'] -= ss

        month_key = date_str[:7]
        self.monthly_trade_count[month_key] = self.monthly_trade_count.get(month_key, 0) + 1

        if self.holdings[code]['shares'] == 0:
            del self.holdings[code]

        self.trades.append({
            'date': date_str, 'code': code, 'name': ETF_DEFS[code]['name'],
            'action': 'SELL', 'shares': ss, 'price': price,
            'amount': proceeds, 'reason': reason
        })
        return ss

def can_build_batch(code, date_str, portfolio):
    """检查是否可以建新批次（≥5日间隔）"""
    if code not in portfolio.batch_dates:
        # Check if this is first time buying (3 batch rule doesn't apply to first buy of new ETF)
        if code not in portfolio.holdings:
            return True

    if code in portfolio.batch_dates:
        last_date = max(portfolio.batch_dates[code])
        d1 = datetime.strptime(date_str, "%Y-%m-%d")
        d2 = datetime.strptime(last_date, "%Y-%m-%d")
        return (d1 - d2).days >= 5

    # Never bought before
    return True

def count_batches(code, portfolio):
    """统计某ETF已建仓批次数"""
    if code in portfolio.batch_dates:
        return len(portfolio.batch_dates[code])
    return 0

def run_simulation(etf_data_all, etf_indicators):
    """主模拟循环"""

    # 收集所有交易日
    all_dates = set()
    for data in etf_data_all.values():
        for d in data:
            if START_DATE <= d['date'] <= END_DATE:
                all_dates.add(d['date'])
    all_dates = sorted(all_dates)

    # 日期->指标索引
    date_indicators = defaultdict(dict)
    for code, inds in etf_indicators.items():
        for ind in inds:
            if START_DATE <= ind['date'] <= END_DATE:
                date_indicators[ind['date']][code] = ind

    # 数据日期->收盘价映射（用于价格回退）
    date_prices = defaultdict(dict)
    for code, data in etf_data_all.items():
        for d in data:
            date_prices[d['date']][code] = d['close']

    # 状态
    portfolio = Portfolio()
    peak_nav = INITIAL_CAPITAL
    max_dd = 0

    print(f"\n模拟 {all_dates[0]} ~ {all_dates[-1]}, {len(all_dates)}个交易日...")

    last_friday_trade = None  # Track last Friday we traded

    for date_str in all_dates:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        is_friday = (dt.weekday() == 4)

        # 获取当前价格
        prices = {}
        for code in ETF_DEFS:
            if code in date_indicators.get(date_str, {}):
                prices[code] = date_indicators[date_str][code]['close']
            else:
                # 回退到最近日期
                for prev_date in sorted(date_prices.keys(), reverse=True):
                    if prev_date <= date_str and code in date_prices[prev_date]:
                        prices[code] = date_prices[prev_date][code]
                        break

        # 评分（仅对可用ETF）
        day_scores = {}
        for code, ind in date_indicators.get(date_str, {}).items():
            ed = ETF_DEFS[code]
            if date_str >= ed['available']:
                sc = score_etf(code, ind, date_str)
                day_scores[code] = sc

        # 计算NAV
        nav = portfolio.get_nav(prices)
        if nav > peak_nav: peak_nav = nav
        dd = (peak_nav - nav) / peak_nav if peak_nav > 0 else 0
        max_dd = max(max_dd, dd)

        # 记录NAV
        portfolio.nav_history.append({
            'date': date_str, 'nav': nav, 'cash': portfolio.cash,
            'scores': {c: s['final_total'] for c, s in day_scores.items()}
        })

        # 闸门D即时响应（非周五也可触发）
        for code, sc in day_scores.items():
            if 'D' in sc.get('gates', {}) and code in portfolio.holdings:
                shares = portfolio.holdings[code]['shares']
                if shares > 0:
                    portfolio.sell(code, shares, sc['close'], date_str, '闸门D强制清仓')
                    print(f"  [{date_str}] ⚠ 闸门D触发: 卖出{ETF_DEFS[code]['name']} {shares}手")

        # 周五调仓
        if is_friday:
            month_key = date_str[:7]
            monthly_trades_so_far = portfolio.monthly_trade_count.get(month_key, 0)

            # 月度调仓限制：≤2次/月
            if monthly_trades_so_far >= 2:
                continue

            trades = generate_friday_trades(portfolio, day_scores, prices, nav, date_str)

            # 执行交易（月度最多执行2笔）
            for trade in trades[:max(0, 2 - monthly_trades_so_far)]:
                if trade['action'] == 'BUY':
                    portfolio.buy(trade['code'], trade['shares'], trade['price'],
                                 date_str, trade['reason'])
                else:
                    portfolio.sell(trade['code'], trade['shares'], trade['price'],
                                  date_str, trade['reason'])

            if trades:
                print(f"  [{date_str}] 周五调仓: NAV={nav:,.0f}, 仓位={portfolio.get_position_pct(prices):.1f}%")
                for t in trades[:max(0, 2 - monthly_trades_so_far)]:
                    a = "买入" if t['action'] == 'BUY' else "卖出"
                    print(f"    {a} {t['name']} {t['shares']}手 @{t['price']:.3f} {t['reason']}")

    # 最终统计
    final_nav = portfolio.get_nav(prices)
    total_return = (final_nav / INITIAL_CAPITAL - 1) * 100
    years = (datetime.strptime(END_DATE, "%Y-%m-%d") - datetime.strptime(START_DATE, "%Y-%m-%d")).days / 365.25

    # 年化波动率
    daily_returns = []
    for i in range(1, len(portfolio.nav_history)):
        r = portfolio.nav_history[i]['nav'] / portfolio.nav_history[i-1]['nav'] - 1
        daily_returns.append(r)
    if daily_returns:
        daily_vol = (sum((r - sum(daily_returns)/len(daily_returns))**2 for r in daily_returns) / len(daily_returns))**0.5
        annual_vol = daily_vol * (252**0.5) * 100
    else:
        annual_vol = 0

    return {
        'final_nav': final_nav,
        'total_return': total_return,
        'max_dd': max_dd * 100,
        'annual_vol': annual_vol,
        'trades': portfolio.trades,
        'nav_history': portfolio.nav_history,
        'holdings': portfolio.holdings,
        'cash': portfolio.cash,
        'prices': prices,
    }

def generate_friday_trades(portfolio, day_scores, prices, nav, date_str):
    """生成周五调仓方案"""
    trades = []

    # 强制清仓（闸门D）- 已在主循环处理

    # 计算可用ETF的评分排序
    available_scores = {c: s for c, s in day_scores.items() if s['final_total'] > 0}

    if not available_scores:
        return trades

    # 按评分排序
    ranked = sorted(available_scores.items(), key=lambda x: x[1]['final_total'], reverse=True)

    # 目标仓位中枢
    # 根据最高评分调整
    top_score = ranked[0][1]['final_total']
    if top_score >= 75:
        target_position_pct = 0.80
    elif top_score >= 60:
        target_position_pct = 0.65
    elif top_score >= 45:
        target_position_pct = 0.50
    else:
        target_position_pct = 0.30

    current_pct = portfolio.get_position_pct(prices)

    # 评分>=55的才可买入，评分<45的应考虑减仓
    buy_candidates = [(c, s) for c, s in ranked if s['final_total'] >= 50]
    sell_candidates = [(c, s) for c, s in ranked if s['final_total'] < 40 and c in portfolio.holdings]

    # 先考虑卖出低评分的
    for code, sc in sell_candidates:
        if code not in portfolio.holdings: continue
        current_shares = portfolio.holdings[code]['shares']
        if current_shares > 0:
            # 卖出所有
            trades.append({
                'code': code, 'name': ETF_DEFS[code]['name'],
                'action': 'SELL', 'shares': current_shares,
                'price': sc['close'],
                'reason': f"评分{sc['final_total']:.0f}减仓"
            })

    # 再考虑买入
    if not buy_candidates:
        return trades

    # 按评分分配仓位
    # 找出评分最高的2-3只
    num_etfs = min(3, len(buy_candidates))
    selected = buy_candidates[:num_etfs]

    # 总权重
    total_score = sum(s['final_total'] for _, s in selected)
    if total_score == 0: return trades

    for code, sc in selected:
        # 计算目标金额
        weight = sc['final_total'] / total_score
        target_amt = nav * target_position_pct * weight
        target_amt = min(target_amt, nav * SINGLE_ETF_CAP)

        # 闸门约束
        if sc['gate_cap'] < target_amt / nav:
            target_amt = nav * sc['gate_cap']
        if sc['gate_min_pos'] > 0 and target_amt < nav * sc['gate_min_pos']:
            target_amt = nav * sc['gate_min_pos']

        price = sc['close']
        if price <= 0: continue

        target_shares = max(0, int(target_amt / (price * 100)))
        current_shares = portfolio.holdings.get(code, {}).get('shares', 0)

        diff = target_shares - current_shares

        if diff > 0 and sc['final_total'] >= 50:
            # 建仓分批检查
            # 如果是首次建仓或批次<3，限制单次买入量
            current_batches = count_batches(code, portfolio)
            max_batch_shares = diff

            if current_batches == 0:
                # 首仓: 限制在目标仓位的1/3
                max_batch_shares = max(1, target_shares // 3)
                if not can_build_batch(code, date_str, portfolio) and code in portfolio.batch_dates:
                    continue  # 间隔不足，跳过
            elif current_batches < 3:
                # 第2-3批: 同样限制
                if not can_build_batch(code, date_str, portfolio):
                    continue
                remaining = target_shares - current_shares
                max_batch_shares = max(1, remaining // (3 - current_batches))

            buy_shares = min(diff, max_batch_shares)
            if buy_shares > 0:
                reason_parts = [f"评分{sc['final_total']:.0f}"]
                if sc.get('corrections'):
                    reason_parts.extend(sc['corrections'])
                trades.append({
                    'code': code, 'name': ETF_DEFS[code]['name'],
                    'action': 'BUY', 'shares': buy_shares,
                    'price': price,
                    'reason': ' '.join(reason_parts)
                })

        elif diff < -2 and sc['final_total'] < 50:
            # 大幅减仓
            sell_shares = min(-diff, current_shares)
            trades.append({
                'code': code, 'name': ETF_DEFS[code]['name'],
                'action': 'SELL', 'shares': sell_shares,
                'price': price,
                'reason': f"评分{sc['final_total']:.0f}减仓"
            })

    return trades

# ============================================================
# 7. 基准计算
# ============================================================

def calc_benchmark(etf_data_all):
    """等权基准"""
    all_dates = set()
    for code, data in etf_data_all.items():
        for d in data:
            if START_DATE <= d['date'] <= END_DATE:
                all_dates.add(d['date'])
    all_dates = sorted(all_dates)

    # 首日价格
    start_prices = {}
    for code in ETF_DEFS:
        avail = ETF_DEFS[code]['available']
        for d in etf_data_all.get(code, []):
            if d['date'] >= avail:
                start_prices[code] = d['close']
                break

    bench_nav = []
    for date_str in all_dates:
        daily_vals = []
        for code in ETF_DEFS:
            avail = ETF_DEFS[code]['available']
            if date_str < avail: continue
            if code not in start_prices: continue
            for d in etf_data_all.get(code, []):
                if d['date'] == date_str and start_prices[code] > 0:
                    daily_vals.append(d['close'] / start_prices[code])
                    break
        if daily_vals:
            bench_nav.append({
                'date': date_str,
                'nav': INITIAL_CAPITAL * sum(daily_vals) / len(daily_vals)
            })

    return bench_nav

# ============================================================
# 8. 报告生成
# ============================================================

def generate_report(result, bench_nav, etf_data_all, etf_indicators):
    """生成Markdown报告"""
    bench_return = 0
    if bench_nav and len(bench_nav) > 1:
        bench_return = (bench_nav[-1]['nav'] / bench_nav[0]['nav'] - 1) * 100

    lines = []

    # 标题
    lines.append("# Promise v3.2 体系 · 2021年7-12月 日线模拟交易报告\n\n")
    lines.append(f"> 生成日期: 2026-05-21 | 模拟引擎: Python v3.2 日线级\n")
    lines.append(f"> 初始资金: {INITIAL_CAPITAL:,.0f}元 | 模拟周期: {START_DATE} ~ {END_DATE}\n")
    lines.append(f"> ETF池: 创业板(159915)、军工(512660)、黄金(518880)、新能源车(515030)、创新药(159992)、人工智能(159819-9月)、科创50(588000-11月)、光伏(515790-12月)\n")
    lines.append(f"> 背景: 7月教育双减冲击、9-10月反弹、11-12月震荡。新能源车暴涨、医药暴跌。\n\n")
    lines.append("---\n\n")

    # 一、绩效总表
    lines.append("## 一、半年绩效总表\n\n")
    lines.append("| 指标 | 数值 |\n")
    lines.append("|------|------|\n")
    lines.append(f"| 期初净值 | {INITIAL_CAPITAL:,.0f}元 |\n")
    lines.append(f"| **半年末净值** | **{result['final_nav']:,.0f}元** |\n")
    lines.append(f"| 累计收益率 | **{result['total_return']:+.1f}%** |\n")
    lines.append(f"| **最大回撤** | **-{result['max_dd']:.1f}%** |\n")
    lines.append(f"| 年化波动率 | {result['annual_vol']:.1f}% |\n")
    lines.append(f"| 总交易次数 | {len(result['trades'])}笔 |\n")
    lines.append(f"| 期末持仓ETF数 | {len(result['holdings'])}只 |\n")
    lines.append(f"| 期末现金 | {result['cash']:,.0f}元 |\n")
    lines.append(f"| 等权基准收益 | {bench_return:+.1f}% |\n")
    lines.append(f"| **超额收益** | **{result['total_return'] - bench_return:+.1f}%** |\n\n")
    lines.append("---\n\n")

    # 二、净值变化（月度快照）
    lines.append("## 二、净值变化（月度快照）\n\n")
    lines.append("| 日期 | 净值 | 现金 | 持仓市值 | 仓位 | 最高分ETF(分) |\n")
    lines.append("|------|------|------|----------|------|---------------|\n")

    shown_months = set()
    for e in result['nav_history']:
        m = e['date'][:7]
        if m not in shown_months and e['date'][-2:] in ['01', '05', '10', '15', '20', '25', '30']:
            shown_months.add(m)
            hv = e['nav'] - e['cash']
            pct = (e['nav'] - e['cash']) / e['nav'] * 100 if e['nav'] > 0 else 0
            top_etf = ""
            if e.get('scores'):
                best = max(e['scores'].items(), key=lambda x: x[1])
                top_etf = f"{ETF_DEFS.get(best[0], {}).get('name', best[0])}({best[1]:.0f})"
            lines.append(f"| {e['date']} | {e['nav']:,.0f} | {e['cash']:,.0f} | {hv:,.0f} | {pct:.1f}% | {top_etf} |\n")

    # 期末日
    last = result['nav_history'][-1]
    if last['date'][:7] not in shown_months:
        hv = last['nav'] - last['cash']
        pct = (last['nav'] - last['cash']) / last['nav'] * 100 if last['nav'] > 0 else 0
        lines.append(f"| {last['date']} | {last['nav']:,.0f} | {last['cash']:,.0f} | {hv:,.0f} | {pct:.1f}% | — |\n")

    lines.append("\n---\n\n")

    # 三、交易记录
    lines.append("## 三、交易记录\n\n")
    lines.append("| # | 日期 | 标的 | 方向 | 手数 | 成交价 | 金额 | 原因 |\n")
    lines.append("|---|------|------|------|------|--------|------|------|\n")
    for i, t in enumerate(result['trades'], 1):
        action = "买入" if t['action'] == 'BUY' else "卖出"
        lines.append(f"| {i} | {t['date']} | {t['name']}({t['code']}) | {action} | {t['shares']} | {t['price']:.3f} | {t['amount']:,.0f} | {t.get('reason','')} |\n")
    if not result['trades']:
        lines.append("| — | — | — | — | — | — | — | (无交易) |\n")
    lines.append("\n---\n\n")

    # 四、半年末持仓
    lines.append("## 四、半年末持仓\n\n")
    lines.append("| 标的 | 代码 | 手数 | 成本价 | 现价 | 市值 | 盈亏率 |\n")
    lines.append("|------|------|------|--------|------|------|--------|\n")
    for code, h in result['holdings'].items():
        name = ETF_DEFS[code]['name']
        cp = result['prices'].get(code, h['cost'])
        mv = h['shares'] * cp * 100
        pnl = (cp - h['cost']) / h['cost'] * 100
        lines.append(f"| {name} | {code} | {h['shares']} | {h['cost']:.3f} | {cp:.3f} | {mv:,.0f} | {pnl:+.1f}% |\n")
    lines.append(f"| 现金 | — | — | — | — | {result['cash']:,.0f} | — |\n")
    lines.append(f"| **合计** | | | | | **{result['final_nav']:,.0f}** | |\n")
    lines.append("\n---\n\n")

    # 五、各ETF半年实际表现
    lines.append("## 五、各ETF半年实际涨跌幅\n\n")
    lines.append("| ETF | 代码 | 入池日 | 首日价 | 半年末价 | 半年涨跌 | 52周高 | 52周低 | 振幅 |\n")
    lines.append("|-----|------|--------|--------|----------|----------|--------|--------|------|\n")

    # 获取期末各ETF的指标数据
    eoy_indicators = {}
    for code, inds in etf_indicators.items():
        # 找到最后一个<=END_DATE的指标
        last_ind = None
        for ind in inds:
            if ind['date'] <= END_DATE:
                last_ind = ind
        if last_ind:
            eoy_indicators[code] = last_ind

    for code in ETF_DEFS:
        data = etf_data_all.get(code, [])
        if not data: continue

        ed = ETF_DEFS[code]
        avail = ed['available']

        # 首日价（入池日）
        first_price = None
        for d in data:
            if d['date'] >= avail:
                first_price = d['close']
                break

        # 半年末价
        last_price = None
        for d in data:
            if d['date'] <= END_DATE:
                last_price = d['close']

        if first_price and last_price:
            chg = (last_price / first_price - 1) * 100

            # 振幅
            filtered = [d for d in data if d['date'] >= avail and d['date'] <= END_DATE]
            if filtered:
                h = max(d['high'] for d in filtered)
                l = min(d['low'] for d in filtered)
                amp = (h / l - 1) * 100
            else:
                amp = 0

            last_ind = eoy_indicators.get(code, {})
            h52 = last_ind.get('high_52w', 0)
            l52 = last_ind.get('low_52w', 0)

            lines.append(f"| {ed['name']} | {code} | {avail} | {first_price:.3f} | {last_price:.3f} | {chg:+.1f}% | {h52:.3f} | {l52:.3f} | {amp:.1f}% |\n")

    lines.append("\n---\n\n")

    # 六、月度关键事件与评分摘要
    lines.append("## 六、月度评分与调仓摘要\n\n")

    monthly_summary = defaultdict(list)
    for e in result['nav_history']:
        m = e['date'][:7]
        monthly_summary[m].append(e)

    for month_key in sorted(monthly_summary.keys()):
        entries = monthly_summary[month_key]
        nav_first = entries[0]['nav']
        nav_last = entries[-1]['nav']
        month_chg = (nav_last / nav_first - 1) * 100

        best_scores = entries[-1].get('scores', {})
        top3 = sorted(best_scores.items(), key=lambda x: x[1], reverse=True)[:3]
        top3_str = ', '.join([f"{ETF_DEFS.get(c, {}).get('name', c)}({s:.0f})" for c, s in top3])

        month_events = {
            '2021-07': '教育双减冲击，新能源车逆市上涨',
            '2021-08': '科技反垄断继续，市场筑底修复',
            '2021-09': '拉闸限电，周期+新能源轮动',
            '2021-10': '政策纠偏，市场情绪回暖',
            '2021-11': '北交所开市，Taper落地',
            '2021-12': '稳增长信号，年末震荡'
        }

        lines.append(f"| {month_key} | {nav_first:,.0f} | {nav_last:,.0f} | {month_chg:+.1f}% | {top3_str} | {month_events.get(month_key, '')} |\n")

    lines.append("\n---\n\n")

    # 七、模拟总结
    lines.append("## 七、模拟总结\n\n")
    lines.append(f"- **半年收益率**: {result['total_return']:+.1f}%\n")
    lines.append(f"- **vs 等权基准**: {result['total_return'] - bench_return:+.1f}%超额\n")
    lines.append(f"- **最大回撤**: -{result['max_dd']:.1f}%\n")
    lines.append(f"- **交易次数**: {len(result['trades'])}笔 (要求≤10笔: {'✅' if len(result['trades']) <= 10 else '❌超限'})\n")
    lines.append(f"- **半年末净值**: {result['final_nav']:,.0f}元\n")
    lines.append(f"- **期末持仓**: {len(result['holdings'])}只ETF, 现金{result['cash']:,.0f}元\n")

    # 2021H2特殊总结
    lines.append("\n### 2021H2 模拟特殊说明\n\n")
    lines.append("- **7月教育双减**: 政策黑天鹅，创新药/创业板短期承压，但新能源车受益双碳政策逆市上涨\n")
    lines.append("- **9-10月反弹**: 拉闸限电事件催生新能源加速布局，但周期股回调\n")
    lines.append("- **全年最大分化**: 新能源车暴涨 vs 医药暴跌，选股/选板块决定收益\n")
    lines.append("- **v3.2体系适配**: 政策面权重反映双碳主线，估值修正捕捉底部机会\n\n")

    lines.append("---\n\n")
    lines.append("*Promise机构 · v3.2日线模拟 · 2026-05-21 · 自动生成*\n")

    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        f.writelines(lines)

    print(f"\n报告已写入: {OUTPUT_PATH}")

# ============================================================
# 主程序
# ============================================================

if __name__ == '__main__':
    print("=" * 60)
    print("Promise v3.2 · 2021年7-12月 日线模拟")
    print("=" * 60)

    print("\n[1] 加载ETF数据...")
    # 加载完整历史（2020-07-01起，用于指标计算）
    etf_data_all = load_history_data(ETF_DEFS)

    if not etf_data_all:
        print("ERR: 未找到任何ETF数据!")
        exit(1)

    print(f"  成功加载 {len(etf_data_all)} 只ETF数据")

    print("\n[2] 计算技术指标...")
    etf_indicators = {}
    for code, data in etf_data_all.items():
        inds = compute_indicators(data)
        etf_indicators[code] = inds
        print(f"  [{code}] {ETF_DEFS[code]['name']}: {len(inds)}条指标")

    print("\n[3] 运行日线模拟...")
    result = run_simulation(etf_data_all, etf_indicators)

    print("\n[4] 计算等权基准...")
    bench_nav = calc_benchmark(etf_data_all)

    print("\n[5] 生成报告...")
    generate_report(result, bench_nav, etf_data_all, etf_indicators)

    print(f"\n{'='*60}")
    print(f"半年末净值: {result['final_nav']:,.0f}元")
    print(f"累计收益率: {result['total_return']:+.1f}%")
    print(f"最大回撤: -{result['max_dd']:.1f}%")
    print(f"交易次数: {len(result['trades'])}笔")
    print(f"期末持仓: {len(result['holdings'])}只")
    if bench_nav and len(bench_nav) > 1:
        bench_return = (bench_nav[-1]['nav'] / bench_nav[0]['nav'] - 1) * 100
        print(f"基准收益: {bench_return:+.1f}%")
        print(f"超额收益: {result['total_return'] - bench_return:+.1f}%")
    print(f"{'='*60}")
