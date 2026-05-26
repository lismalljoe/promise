#!/usr/bin/env python3
"""
Promise v4.1 赚钱力评分脚本 · 动态权重版 + QDII支持
每月首周日运行，对全市场ETF打分排序，生成精选池20只

v4.1更新（vs v4.0）：
  - 四象限动态权重矩阵（替代固定权重30/25/20/15/10）
  - QDII ETF五维调整系数（T1/T2/T3分级折扣）
  - 权重bug修正（原96→修正为100分制，方案B：按比例缩放）
  - 五维置信度标注（🟢高/🟡中/🔴低）

数据输入：每只ETF的K线数据（OHLCV + MA指标）+ 指数PE + 板块资金流
数据输出：评分排名表（含5维得分明细 + 标签 + QDII置信度）
"""

import json
import math
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

# ============================================================
# 配置区（每月首周日更新）
# ============================================================
SCAN_DATE = "2026-05-23"
LOOKBACK_3M = 63
LOOKBACK_1M = 21
LOOKBACK_6M = 126

# ============================================================
# v4.1 四象限动态权重矩阵（修正后100分制，方案B）
# ============================================================
# 原矩阵bug：四象限总计95-96分≠100
# 修正方法：按比例缩放至100分再取整
WEIGHT_MATRIX = {
    "bull": {       # 牛市：趋势为王
        "momentum": 37,  # 原35
        "volume":   26,  # 原25
        "trend":    21,  # 原20
        "capital":  11,  # 原10
        "valuation": 5,  # 原5
    },
    "strong_shock": {  # 震偏强（韵衡修正，线性插值，总和=100, 2026-05-23）
        "momentum": 30,
        "volume":   23,
        "trend":    19,
        "capital":  16,
        "valuation": 12,
    },
    "weak_shock": {    # 震偏弱（韵衡修正，线性插值，总和=100, 2026-05-23）
        "momentum": 23,
        "volume":   19,
        "trend":    18,
        "capital":  21,
        "valuation": 19,
    },
    "bear": {           # 熊市（韵衡修正，归一化，总和=100, 2026-05-23）
        "momentum": 16,
        "volume":   16,
        "trend":    16,
        "capital":  26,
        "valuation": 26,
    },
}

# 验证权重总和
for quadrant, weights in WEIGHT_MATRIX.items():
    total = sum(weights.values())
    assert 99 <= total <= 101, f"{quadrant} 权重={total}，偏离100超过1！"
    # 归一化到100
    if total != 100:
        diff = 100 - total
        # 将差值加到最大权重的维度
        max_dim = max(weights, key=weights.get)
        weights[max_dim] += diff
        print(f"  [WARN] {quadrant} 原始={total}，{max_dim}+{diff} → 100")

# ============================================================
# v4.1 QDII ETF 五维调整系数
# ============================================================
QDII_FACTORS = {
    "T1": {  # 港股QDII（立即开放）：综合折扣~10%
        "momentum": 0.95,
        "volume": 0.95,
        "trend": 0.95,
        "capital": 0.80,
        "valuation": 0.85,
    },
    "T2": {  # 美股QDII（观察期）：综合折扣~18%
        "momentum": 0.90,
        "volume": 0.85,
        "trend": 0.90,
        "capital": 0.70,
        "valuation": 0.85,
    },
    "T3": {  # 日欧亚QDII（仅评分）：综合折扣~23%
        "momentum": 0.85,
        "volume": 0.80,
        "trend": 0.85,
        "capital": 0.65,
        "valuation": 0.80,
    },
}

# QDII ETF列表（代码→分级）
QDII_TIER_MAP = {
    # T1 港股
    "sh513180": "T1", "sz159920": "T1", "sh510900": "T1",
    # T2 美股
    "sh513100": "T2", "sz159941": "T2", "sh513500": "T2", "sz159612": "T2",
    # T3 日欧亚
    "sh513000": "T3", "sh513520": "T3", "sh513030": "T3", "sh513080": "T3",
    # T4 完全排除
    "sh513730": "T4", "sh513390": "T4", "sh513050": "T4",
}

# ============================================================
# 工具门槛检查（同v4.0）
# ============================================================
def check_tool_filter(etf_info: dict) -> Tuple[bool, str]:
    if etf_info.get("days_since_listing", 0) < 365:
        return False, "成立不足1年"
    if etf_info.get("market_cap", 0) < 2_0000_0000:
        return False, f"规模不足2亿"
    if etf_info.get("avg_daily_amount", 0) < 1000_0000:
        return False, f"日均成交不足1000万"
    if etf_info.get("fee_rate", 1.0) > 0.006:
        return False, f"费率过高({etf_info['fee_rate']*100:.2f}%)"
    if etf_info.get("is_leveraged") or etf_info.get("is_inverse") or etf_info.get("is_structured"):
        return False, "杠杆/反向/结构化产品"
    return True, "通过"

# ============================================================
# v4.1 五维评分函数（支持动态满分 + QDII折扣）
# ============================================================

def score_momentum(kline_data: List[dict]) -> float:
    """动量维度：近3月涨跌幅"""
    if len(kline_data) < LOOKBACK_3M:
        return 0.0
    close_3m_ago = kline_data[-LOOKBACK_3M]["close"]
    close_now = kline_data[-1]["close"]
    return (close_now - close_3m_ago) / close_3m_ago * 100


def score_volume(kline_data: List[dict]) -> float:
    """量能维度：近1月日均成交/近3月日均成交"""
    if len(kline_data) < LOOKBACK_3M:
        return 0.0
    recent_1m = [d["amount"] for d in kline_data[-LOOKBACK_1M:]]
    recent_3m = [d["amount"] for d in kline_data[-LOOKBACK_3M:]]
    avg_1m = sum(recent_1m) / len(recent_1m) if recent_1m else 0
    avg_3m = sum(recent_3m) / len(recent_3m) if recent_3m else 1
    return avg_1m / avg_3m if avg_3m > 0 else 0


def score_trend(kline_data: List[dict], ma_data: dict) -> Tuple[float, float]:
    """趋势维度：返回(分位评分, MA60偏离%)"""
    if not kline_data or not ma_data:
        return 0.5, 0  # 0.5 = 中间分位
    latest_close = kline_data[-1]["close"]
    ma20 = ma_data.get("ma20", latest_close)
    ma60 = ma_data.get("ma60", latest_close)
    ma120 = ma_data.get("ma120", latest_close)
    above_ma20 = latest_close > ma20
    ma20_above_ma60 = ma20 > ma60
    ma60_above_ma120 = ma60 > ma120
    if above_ma20 and ma20_above_ma60 and ma60_above_ma120:
        return 1.0, (latest_close - ma60) / ma60 * 100  # 完美多头
    elif latest_close > ma60:
        return 0.75, (latest_close - ma60) / ma60 * 100
    elif latest_close > ma120:
        return 0.5, (latest_close - ma60) / ma60 * 100
    elif latest_close > ma120 * 0.85:
        return 0.25, (latest_close - ma60) / ma60 * 100
    else:
        return 0.0, (latest_close - ma60) / ma60 * 100


def score_capital(etf_info: dict, market_data: dict) -> float:
    """资金维度：板块资金流 + 北向"""
    sector_flow = etf_info.get("sector_flow")
    northbound_5d = market_data.get("northbound_5d", 0)
    score = 0.0
    if sector_flow is not None:
        if sector_flow > 0:
            score += 0.5  # 8/15 → 归一化到0.5
        elif sector_flow > -0.01:
            score += 0.25
    if northbound_5d is not None:
        if northbound_5d > 0:
            score += 0.5  # 7/15 → 归一化到0.5
        elif northbound_5d > -50_0000_0000:
            score += 0.25
    return score  # 0-1 分位


def score_valuation(current_pe: float, pe_52w_low: float, pe_52w_high: float) -> float:
    """估值维度：简易PE分位"""
    if pe_52w_high <= pe_52w_low or current_pe <= 0:
        return 0.5  # 数据不可用，给中性
    percentile = (current_pe - pe_52w_low) / (pe_52w_high - pe_52w_low)
    return max(0, min(1, percentile))  # 0-1，0=低估好


# ============================================================
# 排名映射到满分（0-1分位 → 0-max_score）
# ============================================================
def map_by_rank(raw_values: List[float], reverse: bool = True) -> List[float]:
    """将原始值按排名映射到0-1分位"""
    if not raw_values:
        return []
    n = len(raw_values)
    sorted_vals = sorted(raw_values, reverse=reverse)
    result = []
    for v in raw_values:
        rank = sorted_vals.index(v)
        result.append(1.0 - rank / n if n > 1 else 0.5)
    return result


def map_volume_to_score(volume_ratios: List[float], max_score: int) -> List[float]:
    """量能绝对值映射：>150%→满分, 120-150%→0.75, 100-120%→0.5, 80-100%→0.25, <80%→0"""
    result = []
    for r in volume_ratios:
        if r > 1.5: result.append(1.0)
        elif r > 1.2: result.append(0.72)
        elif r > 1.0: result.append(0.48)
        elif r > 0.8: result.append(0.24)
        else: result.append(0.0)
    return result


# ============================================================
# QDII置信度标注
# ============================================================
def get_qdii_confidence(etf_code: str) -> dict:
    """返回五维置信度"""
    tier = QDII_TIER_MAP.get(etf_code)
    if tier is None:
        return {"momentum": "N/A", "volume": "N/A", "trend": "N/A",
                "capital": "N/A", "valuation": "N/A", "overall": "N/A"}

    if tier == "T1":
        return {"momentum": "🟢", "volume": "🟢", "trend": "🟢",
                "capital": "🟡", "valuation": "🟡", "overall": "🟢中高"}
    elif tier == "T2":
        return {"momentum": "🟢", "volume": "🟡", "trend": "🟡",
                "capital": "🔴", "valuation": "🔴", "overall": "🟡中低"}
    elif tier == "T3":
        return {"momentum": "🟡", "volume": "🟡", "trend": "🟡",
                "capital": "🔴", "valuation": "🔴", "overall": "🔴低"}
    else:  # T4
        return {"momentum": "🔴", "volume": "🔴", "trend": "🔴",
                "capital": "🔴", "valuation": "🔴", "overall": "🔴排除"}


# ============================================================
# 主评分函数
# ============================================================
def run_monthly_scan_v41(etf_list: List[dict], market_data: dict,
                          quadrant: str = "weak_shock") -> List[dict]:
    """
    v4.1月度评分（动态权重+QDII）

    输入：
    - etf_list: ETF列表，每只含 kline_data, ma_data, index_pe 等
    - market_data: 市场全景（北向、大盘资金流等）
    - quadrant: 四象限 ("bull"|"strong_shock"|"weak_shock"|"bear")

    输出：按总分降序排列的评分表
    """
    weights = WEIGHT_MATRIX[quadrant]

    # Phase 1: 计算各维度原始值
    all_momentums = []
    all_volumes = []
    all_trends = []
    all_capitals = []
    all_valuations = []

    etf_data = []
    for etf in etf_list:
        kline = etf.get("kline_data", [])
        if len(kline) < LOOKBACK_3M:
            continue
        ma = etf.get("ma_data", {})

        mom_raw = score_momentum(kline)
        vol_raw = score_volume(kline)
        trend_raw, ma60_pct = score_trend(kline, ma)
        cap_raw = score_capital(etf, market_data)
        val_raw = score_valuation(
            etf.get("current_pe", 0),
            etf.get("pe_52w_low", 0),
            etf.get("pe_52w_high", 100)
        )

        all_momentums.append(mom_raw)
        all_volumes.append(vol_raw)
        all_trends.append(trend_raw)
        all_capitals.append(cap_raw)
        all_valuations.append(val_raw)

        etf_data.append({
            "code": etf["code"],
            "name": etf.get("name", ""),
            "category": etf.get("category", ""),
            "raw_momentum": mom_raw,
            "raw_volume": vol_raw,
            "raw_trend": trend_raw,
            "raw_capital": cap_raw,
            "raw_valuation": val_raw,
            "lot_price": etf.get("lot_price", 0),
            "volatility": etf.get("volatility", 0),
        })

    if not etf_data:
        return []

    # Phase 2: 排名映射
    mom_ranks = map_by_rank([d["raw_momentum"] for d in etf_data], reverse=True)
    vol_ranks = map_volume_to_score([d["raw_volume"] for d in etf_data],
                                     weights["volume"])
    trend_ranks = [d["raw_trend"] for d in etf_data]  # 已在0-1
    cap_ranks = [d["raw_capital"] for d in etf_data]  # 已在0-1
    val_ranks = [1.0 - d["raw_valuation"] for d in etf_data]  # 反转：低PE=高分

    # Phase 3: 合成总分（含QDII折扣）
    results = []
    for i, d in enumerate(etf_data):
        code = d["code"]
        tier = QDII_TIER_MAP.get(code)
        factors = QDII_FACTORS.get(tier, {}) if tier else {}

        raw_scores = {
            "momentum": round(mom_ranks[i] * weights["momentum"], 1),
            "volume": round(vol_ranks[i] * weights["volume"], 1),
            "trend": round(trend_ranks[i] * weights["trend"], 1),
            "capital": round(cap_ranks[i] * weights["capital"], 1),
            "valuation": round(val_ranks[i] * weights["valuation"], 1),
        }

        adjusted = {}
        for dim, score in raw_scores.items():
            factor = factors.get(dim, 1.0)
            adjusted[dim] = round(score * factor, 1)

        total_adjusted = round(sum(adjusted.values()), 1)
        total_raw = round(sum(raw_scores.values()), 1)

        confidence = get_qdii_confidence(code)

        results.append({
            "code": code,
            "name": d["name"],
            "category": d.get("category", ""),
            "qdii_tier": tier or "N/A",
            "total_score": total_adjusted,
            "total_raw": total_raw,
            "momentum": adjusted["momentum"],
            "volume": adjusted["volume"],
            "trend": adjusted["trend"],
            "capital": adjusted["capital"],
            "valuation": adjusted["valuation"],
            "confidence": confidence,
            "lot_price": d["lot_price"],
            "volatility": d["volatility"],
            "raw_momentum_pct": d["raw_momentum"],
        })

    # Phase 4: 排序+标注
    results.sort(key=lambda x: x["total_score"], reverse=True)
    for i, r in enumerate(results):
        r["rank"] = i + 1
        tags = []
        if r["valuation"] >= weights["valuation"] * 0.65 and r["momentum"] < weights["momentum"] * 0.6:
            tags.append("[低估]")
        if r["rank"] <= 5 and r["trend"] >= weights["trend"] * 0.75:
            tags.append("[主线]")
        if r.get("volatility", 0) > 0.25 and r["lot_price"] <= 500:
            tags.append("[高波]")
        if r.get("category") in ["商品", "红利"]:
            tags.append("[防御]")
        if r.get("qdii_tier") == "T1":
            tags.append("[T1港股]")
        if r.get("qdii_tier") == "T2":
            tags.append("[T2观察]")
        r["tags"] = tags

    return results


def print_results(results: List[dict], top_n: int = 20):
    """输出评分排名表"""
    quadrant_names = {"bull": "牛市", "strong_shock": "震强",
                       "weak_shock": "震弱", "bear": "熊市"}
    print(f"\n{'='*110}")
    print(f"  Promise v4.1 赚钱力评分 · 精选池 TOP{top_n}")
    print(f"  扫描日期：{SCAN_DATE} | 象限：{quadrant_names.get(quadrant, quadrant)}")
    print(f"{'='*110}")
    header = f"{'排名':<5} {'代码':<12} {'名称':<18} {'总分':<6} {'动量':<5} {'量能':<5} {'趋势':<5} {'资金':<5} {'估值':<5} {'QDII':<5} {'标签'}"
    print(header)
    print(f"{'-'*110}")

    for r in results[:top_n]:
        conf = r.get("confidence", {})
        conf_overall = conf.get("overall", "")
        tags_str = " ".join(r.get("tags", []))
        print(f"{r['rank']:<5} {r['code']:<12} {r['name']:<18} {r['total_score']:<6.1f} "
              f"{r['momentum']:<5.1f} {r['volume']:<5.1f} {r['trend']:<5.1f} "
              f"{r['capital']:<5.1f} {r['valuation']:<5.1f} {conf_overall:<5} {tags_str}")

    print(f"{'='*110}")
    print(f"  总评选ETF: {len(results)}只 | 精选池: TOP{min(top_n, len(results))}")


if __name__ == "__main__":
    print("""
    ╔══════════════════════════════════════════════════════╗
    ║   Promise v4.1 赚钱力评分 · 动态权重+QDII版           ║
    ║                                                      ║
    ║   v4.1更新：                                          ║
    ║   - 四象限动态权重（牛市/震强/震弱/熊市）             ║
    ║   - QDII ETF 五维调整系数（T1/T2/T3）                ║
    ║   - 权重修正：100分制精确约束                         ║
    ║   - 五维置信度标注                                    ║
    ║                                                      ║
    ║   使用方法：                                          ║
    ║   1. 每月首周日用MCP拉取全市场ETF K线数据             ║
    ║   2. 将数据整理成 etf_list 格式                       ║
    ║   3. run_monthly_scan_v41(etf_list, market_data,      ║
    ║          quadrant="weak_shock")                       ║
    ║   4. print_results(results)                           ║
    ╚══════════════════════════════════════════════════════╝
    """)
