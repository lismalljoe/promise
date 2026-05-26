#!/usr/bin/env python3
"""
Promise v4.0 赚钱力评分脚本
每月首周日运行，对全市场ETF打分排序，生成精选池20只

评分公式：动量30% + 量能25% + 趋势20% + 资金15% + 估值10% = 100分

数据输入：每只ETF的K线数据（OHLCV + MA指标）+ 指数PE + 板块资金流
数据输出：评分排名表（含5维得分明细 + 标签）
"""

import json
import math
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

# ============================================================
# 配置区（每月首周日更新）
# ============================================================
SCAN_DATE = "2026-05-22"  # 扫描日期
LOOKBACK_3M = 63          # 近3月交易日数（动量计算）
LOOKBACK_1M = 21          # 近1月交易日数（量能计算）
LOOKBACK_6M = 126         # 近6月交易日数（趋势计算）

# ============================================================
# 第一层：工具门槛检查
# ============================================================
def check_tool_filter(etf_info: dict) -> Tuple[bool, str]:
    """
    检查ETF是否通过工具门槛（5个条件缺一不可）
    返回 (通过?, 不通过原因)
    """
    # 1. 成立≥1年
    if etf_info.get("days_since_listing", 0) < 365:
        return False, "成立不足1年"

    # 2. 规模≥2亿
    if etf_info.get("market_cap", 0) < 2_0000_0000:
        return False, f"规模不足2亿(当前{etf_info['market_cap']/1e8:.1f}亿)"

    # 3. 日均成交≥1000万
    if etf_info.get("avg_daily_amount", 0) < 1000_0000:
        return False, f"日均成交不足1000万(当前{etf_info['avg_daily_amount']/1e4:.0f}万)"

    # 4. 费率≤0.6%
    if etf_info.get("fee_rate", 1.0) > 0.006:
        return False, f"费率过高({etf_info['fee_rate']*100:.2f}%)"

    # 5. 跟踪指数明确（非结构化/杠杆/反向）
    if etf_info.get("is_leveraged") or etf_info.get("is_inverse") or etf_info.get("is_structured"):
        return False, "杠杆/反向/结构化产品"

    return True, "通过"


# ============================================================
# 第二层：五维赚钱力评分
# ============================================================

def score_momentum(kline_data: List[dict]) -> Tuple[float, float]:
    """
    动量维度（满分30）
    计算近3月涨跌幅，后续需全市场排名后映射到0-30分

    返回 (涨跌幅%, 原始得分)
    """
    if len(kline_data) < LOOKBACK_3M:
        return 0, 0
    close_3m_ago = kline_data[-LOOKBACK_3M]["close"]
    close_now = kline_data[-1]["close"]
    momentum = (close_now - close_3m_ago) / close_3m_ago * 100
    return momentum, 0  # 原始分，排名后再映射


def score_volume(kline_data: List[dict]) -> float:
    """
    量能维度（满分25）
    近1月日均成交额 / 近3月日均成交额

    返回 0-25分
    """
    if len(kline_data) < LOOKBACK_3M:
        return 0

    recent_1m = [d["amount"] for d in kline_data[-LOOKBACK_1M:]]
    recent_3m = [d["amount"] for d in kline_data[-LOOKBACK_3M:]]

    avg_1m = sum(recent_1m) / len(recent_1m) if recent_1m else 0
    avg_3m = sum(recent_3m) / len(recent_3m) if recent_3m else 0

    if avg_3m == 0:
        return 0

    ratio = avg_1m / avg_3m

    if ratio > 1.5:
        return 25
    elif ratio > 1.2:
        return 18
    elif ratio > 1.0:
        return 12
    elif ratio > 0.8:
        return 6
    else:
        return 0


def score_trend(kline_data: List[dict], ma_data: dict) -> float:
    """
    趋势维度（满分20）
    价格与MA20/MA60/MA120的关系

    返回 0-20分
    """
    if not kline_data or not ma_data:
        return 0

    latest_close = kline_data[-1]["close"]
    ma20 = ma_data.get("ma20", latest_close)
    ma60 = ma_data.get("ma60", latest_close)
    ma120 = ma_data.get("ma120", latest_close)

    above_ma20 = latest_close > ma20
    ma20_above_ma60 = ma20 > ma60
    ma60_above_ma120 = ma60 > ma120

    if above_ma20 and ma20_above_ma60 and ma60_above_ma120:
        return 20  # 完美多头排列
    elif latest_close > ma60:
        return 15  # 中期趋势向上
    elif latest_close > ma120:
        return 10  # 震荡
    elif latest_close > ma120 * 0.85:  # 接近MA250区域
        return 5
    else:
        return 0  # 长期空头


def score_capital(sector_flow: Optional[float], northbound_5d: Optional[float]) -> float:
    """
    资金维度（满分15）
    板块近20日主力净流入(8分) + 北向近5日方向(7分)

    返回 0-15分
    """
    score = 0

    # 板块资金流（8分）
    if sector_flow is not None:
        if sector_flow > 0:
            score += 8
        elif sector_flow > -0.01:  # 接近持平
            score += 4

    # 北向资金方向（7分）
    if northbound_5d is not None:
        if northbound_5d > 0:
            score += 7
        elif northbound_5d > -50_0000_0000:  # >-50亿
            score += 3

    return score


def score_valuation(current_pe: float, pe_52w_low: float, pe_52w_high: float) -> float:
    """
    估值维度（满分10）
    简易PE分位 = (当前PE - 52w最低PE) / (52w最高PE - 52w最低PE)

    返回 0-10分
    """
    if pe_52w_high <= pe_52w_low:
        return 5  # 数据不可用，给中性分

    percentile = (current_pe - pe_52w_low) / (pe_52w_high - pe_52w_low)
    percentile = max(0, min(1, percentile))  # 夹到[0,1]

    if percentile < 0.2:
        return 10
    elif percentile < 0.4:
        return 7
    elif percentile < 0.6:
        return 4
    elif percentile < 0.8:
        return 2
    else:
        return 0


# ============================================================
# 排名映射函数
# ============================================================
def map_momentum_to_score(all_momentums: List[float]) -> List[float]:
    """
    将动量原始值按全市场排名映射到0-30分
    """
    if not all_momentums:
        return []

    sorted_mom = sorted(all_momentums, reverse=True)
    n = len(sorted_mom)
    scores = []

    for mom in all_momentums:
        rank = sorted_mom.index(mom)  # 第一个出现的排名
        pct = rank / n if n > 0 else 1

        if pct < 0.1:
            scores.append(30)
        elif pct < 0.2:
            scores.append(24)
        elif pct < 0.3:
            scores.append(18)
        elif pct < 0.5:
            scores.append(9)
        elif pct < 0.7:
            scores.append(3)
        else:
            scores.append(0)

    return scores


# ============================================================
# 标签标注
# ============================================================
def assign_tags(total_score: float, rank: int, momentum_score: float,
                 trend_score: float, valuation_score: float,
                 volatility: float, lot_price: float) -> List[str]:
    """
    给ETF标注标签
    """
    tags = []

    # [低估]：估值分≥7 + 动量分<18
    if valuation_score >= 7 and momentum_score < 18:
        tags.append("[低估]")

    # [主线]：排名前5 + 趋势分≥15
    if rank <= 5 and trend_score >= 15:
        tags.append("[主线]")

    # [高波]：波动率>25% + 1手≤500
    if volatility > 0.25 and lot_price <= 500:
        tags.append("[高波]")

    # [防御]：商品类或高股息类（需额外数据，此处简化）
    # 实际使用时根据分类标签判断

    return tags


# ============================================================
# 主函数：运行全市场评分
# ============================================================
def run_monthly_scan(etf_list: List[dict], market_data: dict) -> List[dict]:
    """
    每月首周日运行全市场ETF评分

    输入：
    - etf_list: 通过工具门槛的ETF列表，每只包含kline_data, ma_data, index_pe等
    - market_data: 市场全景数据（北向、板块资金流等）

    输出：按总分降序排列的评分表
    """
    results = []
    all_momentums = []

    # 第一遍：计算每个维度的原始值
    for etf in etf_list:
        kline = etf.get("kline_data", [])
        if len(kline) < LOOKBACK_3M:
            continue  # 数据不足，跳过

        ma = etf.get("ma_data", {})

        # 动量（先算原始值，后续排名映射）
        mom_raw, _ = score_momentum(kline)
        all_momentums.append(mom_raw)

    # 动量排名映射
    momentum_scores = map_momentum_to_score(all_momentums)

    # 第二遍：完整评分
    for i, etf in enumerate(etf_list):
        kline = etf.get("kline_data", [])
        if len(kline) < LOOKBACK_3M:
            continue

        ma = etf.get("ma_data", {})

        # 各维度得分
        m_score = momentum_scores[i] if i < len(momentum_scores) else 0
        v_score = score_volume(kline)
        t_score = score_trend(kline, ma)
        c_score = score_capital(
            etf.get("sector_flow"),
            market_data.get("northbound_5d")
        )
        val_score = score_valuation(
            etf.get("current_pe", 0),
            etf.get("pe_52w_low", 0),
            etf.get("pe_52w_high", 100)
        )

        total = m_score + v_score + t_score + c_score + val_score

        results.append({
            "code": etf["code"],
            "name": etf["name"],
            "category": etf.get("category", ""),
            "total_score": total,
            "momentum": m_score,
            "volume": v_score,
            "trend": t_score,
            "capital": c_score,
            "valuation": val_score,
            "lot_price": etf.get("lot_price", 0),
            "volatility": etf.get("volatility", 0),
            "index_pe_percentile": etf.get("pe_percentile", None),
        })

    # 按总分降序排列
    results.sort(key=lambda x: x["total_score"], reverse=True)

    # 标注排名和标签
    for i, r in enumerate(results):
        r["rank"] = i + 1
        r["tags"] = assign_tags(
            r["total_score"], i+1, r["momentum"],
            r["trend"], r["valuation"],
            r["volatility"], r["lot_price"]
        )

    return results


# ============================================================
# 精选池输出
# ============================================================
def print_selection_pool(results: List[dict], top_n: int = 20):
    """打印精选池排名表"""
    print(f"\n{'='*100}")
    print(f"Promise v4.0 赚钱力评分 · 精选池 TOP{top_n}")
    print(f"扫描日期：{SCAN_DATE}")
    print(f"{'='*100}")
    print(f"{'排名':<5} {'代码':<12} {'名称':<18} {'总分':<6} {'动量':<5} {'量能':<5} {'趋势':<5} {'资金':<5} {'估值':<5} {'标签'}")
    print(f"{'-'*100}")

    for r in results[:top_n]:
        tags_str = " ".join(r["tags"]) if r["tags"] else ""
        print(f"{r['rank']:<5} {r['code']:<12} {r['name']:<18} {r['total_score']:<6} "
              f"{r['momentum']:<5} {r['volume']:<5} {r['trend']:<5} "
              f"{r['capital']:<5} {r['valuation']:<5} {tags_str}")

    print(f"{'='*100}")
    print(f"总评分ETF数: {len(results)}")

    # 统计
    over60 = sum(1 for r in results if r['total_score'] >= 60)
    over40 = sum(1 for r in results if r['total_score'] >= 40)
    print(f"≥60分: {over60}只 | ≥40分: {over40}只 | <40分: {len(results)-over40}只")


# ============================================================
# 三框架候选筛选
# ============================================================
def filter_by_framework(results: List[dict], market_quadrant: str) -> dict:
    """
    按三框架筛选候选
    """
    framework_candidates = {
        "long": [],   # 长仓候选
        "mid": [],    # 中仓候选
        "short": []   # 短仓候选
    }

    for r in results:
        # 长仓候选：赚钱力前15 + PE分位<40% + 1手≤2500
        if (r["rank"] <= 15 and
            r.get("index_pe_percentile", 1.0) < 0.4 and
            r["lot_price"] <= 2500):
            framework_candidates["long"].append(r)

        # 中仓候选：赚钱力前5 + 趋势≥15 + 1手≤1000
        if (r["rank"] <= 5 and
            r["trend"] >= 15 and
            r["lot_price"] <= 1000):
            framework_candidates["mid"].append(r)

        # 短仓候选：波动率>25% + 成交>5000万 + 1手≤500
        if (r.get("volatility", 0) > 0.25 and
            r["lot_price"] <= 500):
            framework_candidates["short"].append(r)

    # 中仓：震弱/熊市强制空仓
    if market_quadrant in ["震弱", "熊市"]:
        framework_candidates["mid"] = []

    return framework_candidates


# ============================================================
# 使用说明
# ============================================================
if __name__ == "__main__":
    print("""
╔══════════════════════════════════════════════════════╗
║   Promise v4.0 赚钱力评分脚本                         ║
║                                                      ║
║   使用方法：                                          ║
║   1. 每月首周日，用MCP拉取全市场ETF数据               ║
║   2. 将数据整理成脚本要求的格式                       ║
║   3. 运行 run_monthly_scan(etf_list, market_data)     ║
║   4. 调用 print_selection_pool(results) 查看精选池    ║
║   5. 调用 filter_by_framework(results, quadrant)      ║
║                                                      ║
║   数据格式要求见脚本同级目录 README_数据格式.md       ║
╚══════════════════════════════════════════════════════╝
    """)
