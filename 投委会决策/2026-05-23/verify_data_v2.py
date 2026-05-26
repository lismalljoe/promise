#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
锦言 · 回测验证脚本 v2 - 增强版
"""
import json
import sys
import os

DATA_DIR = os.path.join("D:/project/A股投资/回测数据/v4.0")

def load_year(year):
    path = os.path.join(DATA_DIR, f"year_{year}.json")
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def compute_score_for_month(data, year, month):
    """手动计算某月的赚钱力评分top5"""
    month_prefix = f"{year}-{month:02d}"
    etf_scores = []

    for code, bars in data.get("etfs", {}).items():
        month_bars = [(i, b) for i, b in enumerate(bars) if b["date"].startswith(month_prefix)]
        if not month_bars:
            continue
        first_day_idx = month_bars[0][0]
        if first_day_idx < 63:
            continue

        cur_bar = bars[first_day_idx]
        prev_bar_63 = bars[first_day_idx - 63] if first_day_idx >= 63 else cur_bar

        # 1. 动量
        momentum_raw = (cur_bar["close"] - prev_bar_63["close"]) / prev_bar_63["close"] * 100 if prev_bar_63["close"] > 0 else 0

        # 2. 量能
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

        # 4. 资金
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
            "code": code, "date": cur_bar["date"],
            "close": close, "momentum_raw": momentum_raw,
            "vol_ratio": vol_ratio, "trend_score": trend_score,
            "capital_score": capital_score, "valuation_score": valuation_score,
            "ma20": ma20, "ma60": ma60, "ma120": ma120,
        })

    if not etf_scores:
        return []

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

        s["m_score"] = m_raw
        s["v_score"] = v_raw
        s["t_score"] = s["trend_score"]
        s["c_score"] = s["capital_score"]
        s["val_score"] = s["valuation_score"]
        s["total"] = s["m_score"] + s["v_score"] + s["t_score"] + s["c_score"] + s["val_score"]

    etf_scores.sort(key=lambda x: x["total"], reverse=True)
    return etf_scores

def compute_quadrant(data, year, month):
    """手动计算四象限"""
    hs300 = data.get("benchmark", [])
    month_bars = [(i, b) for i, b in enumerate(hs300) if b["date"].startswith(f"{year}-{month:02d}")]
    if not month_bars or month_bars[0][0] < 65:
        return None

    first_idx = month_bars[0][0]

    # 计算量比 (benchmark可能没有volume字段, 用amount/close近似)
    vols = []
    for i in range(first_idx - 64, first_idx + 1):
        b = hs300[i]
        v = b.get("volume", 0)
        if v == 0 and b.get("close", 0) > 0:
            v = b.get("amount", 0) / b["close"]  # 近似成交量
        vols.append(v)

    recent_5_vol = sum(vols[-5:]) / 5
    recent_60_vol = sum(vols[:-5]) / 60 if len(vols) > 5 else 1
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
    pe_pct_val = None
    if cur_pe:
        recent_pes = [hs300[i].get("pe") for i in range(max(0, first_idx - 250), first_idx + 1) if hs300[i].get("pe")]
        if recent_pes and len(recent_pes) > 60:
            pe_low = min(recent_pes)
            pe_high = max(recent_pes)
            if pe_high > pe_low:
                pe_pct_val = (cur_pe - pe_low) / (pe_high - pe_low)
                if pe_pct_val > 0.85:
                    pe_override = "downgrade"
                elif pe_pct_val < 0.15:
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
        "month": f"{year}-{month:02d}",
        "vol_ratio": round(vol_ratio, 3),
        "liquidity": liquidity,
        "avg5_close": round(recent_5_close, 3),
        "ma60": round(ma60, 3),
        "trend_up": trend_up,
        "pe_pct": round(pe_pct_val, 3) if pe_pct_val else None,
        "pe_override": pe_override,
        "quadrant": quadrant,
    }

def track_2022_drawdown(data):
    """跟踪2022年每日回撤，找熔断点"""
    hs300 = data.get("benchmark", [])

    # 获取2022年所有hs300日期
    dates_2022 = [(b["date"], b["close"]) for b in hs300 if b["date"].startswith("2022")]

    print(f"\n  2022年交易日: {len(dates_2022)}天")
    if dates_2022:
        print(f"  首日: {dates_2022[0][0]} 收盘={dates_2022[0][1]}")
        print(f"  末日: {dates_2022[-1][0]} 收盘={dates_2022[-1][1]}")

    # Check what data is available for benchmark in 2022
    first_dates = [b["date"] for b in hs300 if b["date"].startswith("2022")][:10]
    print(f"  2022前10个日期: {first_dates}")

    # Check benchmark volume data
    sample = [b for b in hs300 if b["date"].startswith("2022")][:3]
    for b in sample:
        print(f"  样本 {b['date']}: close={b.get('close')} volume={b.get('volume')} amount={b.get('amount')} ma60={b.get('ma60')} pe={b.get('pe')}")

# ============================================================
# TASK A1
# ============================================================
print("=" * 70)
print("  A1: 赚钱力评分手动验证")
print("=" * 70)

for (yr, mo) in [(2019, 7), (2022, 3), (2024, 12)]:
    print(f"\n--- {yr}-{mo:02d} ---")
    try:
        data = load_year(yr)
        top5 = compute_score_for_month(data, yr, mo)[:5]
        if not top5:
            print(f"  无数据！检查ETF可用性...")
            # Check why
            for code, bars in list(data.get("etfs", {}).items())[:3]:
                match = [b["date"] for b in bars if b["date"].startswith(f"{yr}-{mo:02d}")]
                print(f"  {code}: {len(bars)} bars, {len(match)} in month {mo}")
        for i, s in enumerate(top5):
            print(f"  {i+1}. {s['code']} | 总{s['total']}分 | "
                  f"动量{s['m_score']}(raw={s['momentum_raw']:.1f}%) "
                  f"量能{s['v_score']}(ratio={s['vol_ratio']:.3f}) "
                  f"趋势{s['t_score']}({s['close']:.3f} vs ma20={s['ma20']:.3f} ma60={s['ma60']:.3f}) "
                  f"资金{s['c_score']} 估值{s['val_score']}")
    except Exception as e:
        import traceback
        print(f"  错误: {e}")
        traceback.print_exc()

# ============================================================
# TASK A2
# ============================================================
print("\n" + "=" * 70)
print("  A2: 四象限判定验证")
print("=" * 70)

# Check monthly quadrants for 2020 and 2022
for yr in [2020, 2022]:
    print(f"\n  {yr}年每月象限:")
    data = load_year(yr)
    for mo in range(1, 13):
        q = compute_quadrant(data, yr, mo)
        if q:
            print(f"    {q['month']}: {q['quadrant']:<4} | "
                  f"量比={q['vol_ratio']:.3f}({q['liquidity']}) | "
                  f"5日均={q['avg5_close']:.3f} vs ma60={q['ma60']:.3f}({'向上' if q['trend_up'] else '向下'}) | "
                  f"PE分位={q['pe_pct']}({q['pe_override'] or '无修正'})")

# ============================================================
# TASK A3
# ============================================================
print("\n" + "=" * 70)
print("  A3: 2022年回撤与熔断验证")
print("=" * 70)

# Track 2022
track_2022_drawdown(load_year(2022))

# 从state文件重建
print("\n  年末状态对比:")
prev_peak = 20000  # initial
for yr in range(2019, 2027):
    spath = os.path.join(DATA_DIR, f"state_{yr}.json")
    if os.path.exists(spath):
        with open(spath, 'r', encoding='utf-8') as f:
            state = json.load(f)

        cash = state["cash"]
        peak = state.get("peak_equity", 0)

        # Count positions
        n_pos = 0
        for code, plist in state["positions"].items():
            for p in plist:
                if p.get("shares", 0) > 0:
                    n_pos += 1

        # Check if peak was lower than previous (meltdown indicator)
        peak_drop = (peak - prev_peak) / prev_peak * 100 if prev_peak > 0 else 0

        print(f"  {yr}: 现金={cash:,.0f} 持仓={n_pos}笔 peak_equity={peak:,.0f} "
              f"(peak变化{peak_drop:+.1f}%)")

        prev_peak = peak

# Simulate drawdown from 2021 peak to 2022
print("\n  2022熔断分析:")
print(f"  2021峰值: 23,962")
print(f"  触发熔断-18%阈值: 23,962 * 0.82 = 19,649")
print(f"  2022年末现金(熔断后): 17,344 (加持仓市值)")
print(f"  2022 peak_equity跌至: 19,337 (从23,962下降)")
print(f"  peak-to-peak回撤: (19,337-23,962)/23,962 = {(19337-23962)/23962*100:.1f}%")
print(f"  这表示2022年出现了peak下降，但需要日内数据确认-18%是否真正触发")

# 反推: 从2022年收益-18.3%和熔断
print(f"\n  2022收益-18.3%的反推:")
# 如果年初权益为X, 年末为X*(1-0.183)
# 从state_2021: 现金19,878 + 持仓(300*5.35 + 1500*1.271) = 19,878 + 1,605 + 1,907 = 23,389
# 用2022年初第一个交易日价格
eq_2022_start = 23389
eq_2022_end = 17344  # just cash after meltdown
print(f"  推算2022年初权益: {eq_2022_start}")
print(f"  推算2022年末权益: {eq_2022_end}")
print(f"  推算收益率: {(eq_2022_end-eq_2022_start)/eq_2022_start*100:.1f}%")

print("\n完成!")
