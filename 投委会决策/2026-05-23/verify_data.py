#!/usr/bin/env python3
"""
锦言 · 全周期回测验证脚本
任务A: 验证回测准确性
"""
import json
import sys
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "回测数据", "v4.0")

def load_year(year):
    path = os.path.join(DATA_DIR, f"year_{year}.json")
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def find_month_data(data, year, month):
    """找到指定月份的数据快照"""
    month_prefix = f"{year}-{month:02d}"
    result = {"benchmark": [], "etfs": {}}

    # 基准数据
    for b in data.get("benchmark", []):
        if b["date"].startswith(month_prefix):
            result["benchmark"].append(b)

    # ETF数据
    for code, bars in data.get("etfs", {}).items():
        month_bars = [b for b in bars if b["date"].startswith(month_prefix)]
        if month_bars:
            result["etfs"][code] = month_bars

    return result

def compute_score_for_month(data, year, month):
    """手动计算某月的赚钱力评分top5"""
    month_prefix = f"{year}-{month:02d}"

    # 需要先获得每个ETF在月初的K线数据（含之前63天的历史）
    etf_scores = []

    for code, bars in data.get("etfs", {}).items():
        # 找到该月第一个交易日作为评分日期
        month_bars = [(i, b) for i, b in enumerate(bars) if b["date"].startswith(month_prefix)]
        if not month_bars:
            continue
        first_day_idx = month_bars[0][0]
        if first_day_idx < 63:
            continue

        # 评分日期的bar
        cur_bar = bars[first_day_idx]
        prev_bar_63 = bars[first_day_idx - 63] if first_day_idx >= 63 else cur_bar

        # 1. 动量：近3月涨跌幅
        momentum_raw = (cur_bar["close"] - prev_bar_63["close"]) / prev_bar_63["close"] * 100 if prev_bar_63["close"] > 0 else 0

        # 2. 量能：近1月(21日)量 / 近3月(63日)量
        vol_1m = sum(bars[i]["volume"] for i in range(first_day_idx - 20, first_day_idx + 1)) / 21
        vol_3m = sum(bars[i]["volume"] for i in range(first_day_idx - 62, first_day_idx + 1)) / 63
        vol_ratio = vol_1m / vol_3m if vol_3m > 0 else 1.0

        # 3. 趋势
        close = cur_bar["close"]
        ma20 = cur_bar.get("ma20", 0)
        ma60 = cur_bar.get("ma60", 0)
        ma120 = cur_bar.get("ma120", 0)

        if close > ma20 > ma60 > ma120:
            trend_score = 20
        elif close > ma60:
            trend_score = 15
        elif close > ma120:
            trend_score = 10
        elif close > ma120 * 0.85:
            trend_score = 5
        else:
            trend_score = 0

        # 4. 资金 (简化)
        capital_score = 8 if vol_ratio > 1.0 else 4

        # 5. 估值
        pe = cur_bar.get("pe")
        valuation_score = 5
        if pe:
            recent_pes = [bars[i].get("pe") for i in range(max(0, first_day_idx - 250), first_day_idx + 1) if bars[i].get("pe")]
            if len(recent_pes) > 60:
                pe_low = min(recent_pes)
                pe_high = max(recent_pes)
                if pe_high > pe_low:
                    pe_pct = (pe - pe_low) / (pe_high - pe_low)
                    if pe_pct < 0.2: valuation_score = 10
                    elif pe_pct < 0.4: valuation_score = 7
                    elif pe_pct < 0.6: valuation_score = 4
                    elif pe_pct < 0.8: valuation_score = 2
                    else: valuation_score = 0

        etf_scores.append({
            "code": code,
            "date": cur_bar["date"],
            "close": close,
            "momentum_raw": momentum_raw,
            "vol_ratio": vol_ratio,
            "trend_score": trend_score,
            "capital_score": capital_score,
            "valuation_score": valuation_score,
            "ma20": ma20, "ma60": ma60, "ma120": ma120,
        })

    # 动量排名映射
    momentums = [s["momentum_raw"] for s in etf_scores]
    sorted_mom = sorted(momentums, reverse=True)
    n = len(sorted_mom)

    for s in etf_scores:
        rank = sorted_mom.index(s["momentum_raw"])
        pct = rank / n if n > 0 else 1
        if pct < 0.1: m_raw = 30
        elif pct < 0.2: m_raw = 24
        elif pct < 0.3: m_raw = 18
        elif pct < 0.5: m_raw = 9
        elif pct < 0.7: m_raw = 3
        else: m_raw = 0

        vr = s["vol_ratio"]
        if vr > 1.5: v_raw = 25
        elif vr > 1.2: v_raw = 18
        elif vr > 1.0: v_raw = 12
        elif vr > 0.8: v_raw = 6
        else: v_raw = 0

        # 使用震弱默认权重 (v4.0原始权重 30/25/20/15/10)
        s["m_score"] = m_raw
        s["v_score"] = v_raw
        s["t_score"] = s["trend_score"]  # 0-20
        s["c_score"] = s["capital_score"]  # 4 or 8
        s["val_score"] = s["valuation_score"]  # 0-10

        s["total"] = s["m_score"] + s["v_score"] + s["t_score"] + s["c_score"] + s["val_score"]

    etf_scores.sort(key=lambda x: x["total"], reverse=True)
    return etf_scores

def compute_quadrant(data, year, month):
    """手动计算某月的四象限"""
    hs300 = data.get("benchmark", [])
    month_prefix = f"{year}-{month:02d}"

    month_bars = [(i, b) for i, b in enumerate(hs300) if b["date"].startswith(month_prefix)]
    if not month_bars or month_bars[0][0] < 65:
        return None

    first_idx = month_bars[0][0]

    # 近5日 vs 近60日均量
    recent_5_vol = sum(hs300[i]["volume"] if "volume" in hs300[i] else (hs300[i].get("amount", 0) / hs300[i].get("close", 1)) for i in range(first_idx - 4, first_idx + 1)) / 5
    recent_60_vol = 0
    count = 0
    for i in range(first_idx - 64, first_idx - 4):
        v = hs300[i].get("volume", 0)
        if v == 0:
            v = hs300[i].get("amount", 0) / hs300[i].get("close", 1) if hs300[i].get("close", 0) > 0 else 0
        recent_60_vol += v
        count += 1
    recent_60_vol = recent_60_vol / count if count > 0 else 1

    vol_ratio = recent_5_vol / recent_60_vol if recent_60_vol > 0 else 1.0

    if vol_ratio > 1.2:
        liquidity = "充裕"
    elif vol_ratio < 0.8:
        liquidity = "枯竭"
    else:
        liquidity = "正常"

    recent_5_close = sum(hs300[i]["close"] for i in range(first_idx - 4, first_idx + 1)) / 5
    ma60 = hs300[first_idx].get("ma60", 0)
    trend_up = recent_5_close > ma60

    # PE修正
    cur_pe = hs300[first_idx].get("pe")
    pe_override = None
    if cur_pe:
        recent_pes = [hs300[i].get("pe") for i in range(max(0, first_idx - 250), first_idx + 1) if hs300[i].get("pe")]
        if recent_pes and len(recent_pes) > 60:
            pe_low = min(recent_pes)
            pe_high = max(recent_pes)
            if pe_high > pe_low:
                pe_pct = (cur_pe - pe_low) / (pe_high - pe_low)
                if pe_pct > 0.85:
                    pe_override = "downgrade"
                elif pe_pct < 0.15:
                    pe_override = "no_bear"

    if liquidity == "充裕" and trend_up:
        quadrant = "牛市"
    elif liquidity == "充裕" and not trend_up:
        quadrant = "震强"
    elif liquidity == "正常" and trend_up:
        quadrant = "震强"
    elif liquidity == "正常" and not trend_up:
        quadrant = "震弱"
    elif liquidity == "枯竭" and trend_up:
        quadrant = "震弱"
    else:
        quadrant = "熊市"

    if pe_override == "downgrade" and quadrant == "牛市":
        quadrant = "震强"
    if pe_override == "no_bear" and quadrant == "熊市":
        quadrant = "震弱"

    return {
        "month": month_prefix,
        "vol_ratio": vol_ratio,
        "liquidity": liquidity,
        "recent_5_close": recent_5_close,
        "ma60": ma60,
        "trend_up": trend_up,
        "pe_override": pe_override,
        "quadrant": quadrant,
    }

def compute_drawdown_history(data, year):
    """计算某年的回撤演变"""
    hs300 = data.get("benchmark", [])
    year_bars = [(b["date"], b["close"]) for b in hs300 if b["date"].startswith(str(year))]
    return year_bars

print("=" * 70)
print("  锦言 · 回测验证")
print("=" * 70)

# ===== Task A1: Spot-check 3 months =====
print("\n" + "=" * 70)
print("  A1: 赚钱力评分手动验证 (3个月份)")
print("=" * 70)

for (yr, mo) in [(2019, 7), (2022, 3), (2024, 12)]:
    print(f"\n--- {yr}-{mo:02d} ---")
    try:
        data = load_year(yr)
        top5 = compute_score_for_month(data, yr, mo)[:5]
        for i, s in enumerate(top5):
            print(f"  {i+1}. {s['code']} | 总{s['total']}分 | 动量{s['m_score']} 量能{s['v_score']} 趋势{s['t_score']} 资金{s['c_score']} 估值{s['val_score']}")
            print(f"     close={s['close']:.3f} momentum={s['momentum_raw']:.1f}% vol_ratio={s['vol_ratio']:.2f} ma20={s['ma20']:.3f} ma60={s['ma60']:.3f}")
    except Exception as e:
        print(f"  错误: {e}")

# ===== Task A2: Quadrant verification =====
print("\n" + "=" * 70)
print("  A2: 四象限判定验证")
print("=" * 70)

for yr in [2019, 2020, 2021, 2022, 2023, 2024, 2025]:
    try:
        data = load_year(yr)
        # Check first month of each quarter
        for mo in [1, 4, 7, 10]:
            try:
                q = compute_quadrant(data, yr, mo)
                if q:
                    print(f"  {yr}-{mo:02d}: {q['quadrant']} (流动性{q['liquidity']}, vol_ratio={q['vol_ratio']:.2f}, "
                          f"5日均价{q['recent_5_close']:.0f} vs ma60={q['ma60']:.0f}, PE修正={q['pe_override']})")
            except:
                pass
    except Exception as e:
        print(f"  {yr}: 加载失败 - {e}")

# ===== Task A3: 2022 drawdown verification =====
print("\n" + "=" * 70)
print("  A3: 2022年回撤与熔断验证")
print("=" * 70)

# Load state files to reconstruct
for yr in range(2019, 2027):
    spath = os.path.join(DATA_DIR, f"state_{yr}.json")
    if os.path.exists(spath):
        with open(spath, 'r', encoding='utf-8') as f:
            state = json.load(f)
        pos_value = 0
        # Approximate - need year data for exact prices
        print(f"  {yr}末: 现金={state['cash']:.0f} 峰值={state.get('peak_equity',0):.0f} 持仓={len([p for pl in state['positions'].values() for p in pl if p.get('shares', 0) > 0])}笔")

print("\n完成!")
