#!/usr/bin/env python3
"""
Promise v4.1 ETF赚钱力评分 · 2026-05-27执行
盈丰产出：9只候选ETF完整评分 + 数据完整性验证

数据来源：
  - 本地ETF日线JSON（OHLCV，截止2026-05-22）
  - akshare fund_etf_spot_em (实时报价/成交额/资金流)
  - Web搜索获取跟踪指数PE分位
"""

import json
import os
import math
import sys
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

# ============================================================
# 配置
# ============================================================
SCAN_DATE = "2026-05-27"
LOOKBACK_3M = 63
LOOKBACK_1M = 21

# 9只候选ETF
TARGET_ETFS = [
    {"code": "588000", "name": "科创50ETF", "exchange": "sh", "full_code": "sh588000",
     "index_code": "sh000688", "index_name": "科创50"},
    {"code": "159915", "name": "创业板ETF", "exchange": "sz", "full_code": "sz159915",
     "index_code": "sz399006", "index_name": "创业板指"},
    {"code": "588200", "name": "科创芯片ETF", "exchange": "sh", "full_code": "sh588200",
     "index_code": "sh000685", "index_name": "科创芯片"},
    {"code": "159819", "name": "人工智能ETF", "exchange": "sz", "full_code": "sz159819",
     "index_code": "sh931071", "index_name": "人工智能"},
    {"code": "562500", "name": "机器人ETF", "exchange": "sh", "full_code": "sh562500",
     "index_code": "shH30590", "index_name": "中证机器人"},
    {"code": "515030", "name": "新能源车ETF", "exchange": "sh", "full_code": "sh515030",
     "index_code": "sz399976", "index_name": "CS新能车"},
    {"code": "515790", "name": "光伏ETF", "exchange": "sh", "full_code": "sh515790",
     "index_code": "sh931151", "index_name": "光伏产业"},
    {"code": "512660", "name": "军工ETF", "exchange": "sh", "full_code": "sh512660",
     "index_code": "sz399967", "index_name": "中证军工"},
    {"code": "159992", "name": "创新药ETF", "exchange": "sz", "full_code": "sz159992",
     "index_code": "sh931152", "index_name": "创新药"},
]

# 通过Web搜索获取的跟踪指数PE分位数据 (2026-05-27)
# score_valuation需要: (current_pe, pe_52w_low, pe_52w_high)
# 我们用percentile直接: val_score = 1.0 - percentile/100
INDEX_VALUATION = {
    "sh000688": {"current_pe": 168, "percentile": 94.0, "source": "东方财富/申万 2026-05-22"},  # 科创50
    "sz399006": {"current_pe": 48,  "percentile": 51.0, "source": "申万宏源 2026-05-17"},        # 创业板指
    "sh000685": {"current_pe": 192, "percentile": 92.4, "source": "每日经济新闻 2026-05-13"},     # 科创芯片
    "sh931071": {"current_pe": 68,  "percentile": 91.0, "source": "微信公众号 2026-03~05"},       # 人工智能
    "shH30590": {"current_pe": None, "percentile": None, "source": "未找到数据"},                  # 机器人
    "sz399976": {"current_pe": 31,  "percentile": 35.0, "source": "理杏仁 2026-01 + 估算"},        # CS新能车(估值偏低)
    "sh931151": {"current_pe": 19,  "percentile": 30.0, "source": "券商研报 估算"},                # 光伏产业
    "sz399967": {"current_pe": 77,  "percentile": 70.4, "source": "蛋卷基金 2026-05-18"},          # 中证军工
    "sh931152": {"current_pe": 40,  "percentile": 20.0, "source": "东方财富 2026-05-19"},          # 创新药
}

# 板块资金流 (从akshare spot数据获取)
# key=ETF代码, value={"main_net_flow": 主力净流入, "main_flow_pct": 主力净占比%}
SECTOR_FLOW = {}

# ============================================================
# v4.1 四象限动态权重矩阵 (震偏强)
# ============================================================
WEIGHT_MATRIX = {
    "bull": {"momentum": 37, "volume": 26, "trend": 21, "capital": 11, "valuation": 5},
    "strong_shock": {"momentum": 30, "volume": 23, "trend": 19, "capital": 16, "valuation": 12},
    "weak_shock": {"momentum": 23, "volume": 19, "trend": 18, "capital": 21, "valuation": 19},
    "bear": {"momentum": 16, "volume": 16, "trend": 16, "capital": 26, "valuation": 26},
}

# ============================================================
# 数据读取
# ============================================================
DATA_DIR = "D:/project/A股投资/数据/ETF日线"

def load_local_etf_data(code: str) -> Optional[List[dict]]:
    """读取本地ETF日线JSON"""
    fn = f"etf_{code}_daily.json"
    fp = os.path.join(DATA_DIR, fn)
    if not os.path.exists(fp):
        return None
    with open(fp, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data

# ============================================================
# 工具函数
# ============================================================
def calc_sma(data: List[dict], field: str, period: int) -> List[float]:
    """计算简单移动平均"""
    vals = [d[field] for d in data]
    result = []
    for i in range(len(vals)):
        if i < period - 1:
            result.append(vals[i])
        else:
            result.append(sum(vals[i-period+1:i+1]) / period)
    return result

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

def map_volume_to_score(volume_ratios: List[float]) -> List[float]:
    """量能绝对值映射"""
    result = []
    for r in volume_ratios:
        if r > 1.5: result.append(1.0)
        elif r > 1.2: result.append(0.72)
        elif r > 1.0: result.append(0.48)
        elif r > 0.8: result.append(0.24)
        else: result.append(0.0)
    return result

# ============================================================
# 五维评分函数
# ============================================================
def score_momentum(kline: List[dict]) -> float:
    """动量：近3月涨跌幅 (%)"""
    close_3m = kline[-LOOKBACK_3M]["close"]
    close_now = kline[-1]["close"]
    return (close_now - close_3m) / close_3m * 100

def score_volume(kline: List[dict]) -> float:
    """量能：近1月日均成交额 / 近3月日均成交额"""
    # 近似：amount ≈ close * volume
    recent_1m = [kline[i]["close"] * kline[i]["volume"] for i in range(-LOOKBACK_1M, 0)]
    recent_3m = [kline[i]["close"] * kline[i]["volume"] for i in range(-LOOKBACK_3M, 0)]
    avg_1m = sum(recent_1m) / len(recent_1m)
    avg_3m = sum(recent_3m) / len(recent_3m)
    return avg_1m / avg_3m if avg_3m > 0 else 0

def score_trend(kline: List[dict], ma20: float, ma60: float, ma120: float) -> Tuple[float, float]:
    """趋势：(分位评分, MA60偏离%)"""
    close = kline[-1]["close"]
    above_ma20 = close > ma20
    ma20_above_ma60 = ma20 > ma60
    ma60_above_ma120 = ma60 > ma120
    ma60_dev = (close - ma60) / ma60 * 100
    if above_ma20 and ma20_above_ma60 and ma60_above_ma120:
        return 1.0, ma60_dev
    elif close > ma60:
        return 0.75, ma60_dev
    elif close > ma120:
        return 0.5, ma60_dev
    elif close > ma120 * 0.85:
        return 0.25, ma60_dev
    else:
        return 0.0, ma60_dev

def score_capital(main_net_flow: float, main_flow_pct: float) -> float:
    """资金：主力资金流向"""
    score = 0.5  # 默认中性
    if main_net_flow > 0:
        if main_flow_pct > 2:
            score = 1.0  # 主力大幅流入
        else:
            score = 0.75
    elif main_net_flow == 0:
        score = 0.5  # 未获取到数据
    else:
        if main_flow_pct < -2:
            score = 0.0  # 主力大幅流出
        else:
            score = 0.25
    return score

def score_valuation(percentile: Optional[float]) -> float:
    """估值：返回PE分位值 0=低估(好) 1=高估(坏)"""
    if percentile is None:
        return 0.5  # 数据不可用，中性
    p = percentile / 100.0  # 转为0-1
    # 直接返回分位：0=最便宜(好), 1=最贵(坏)
    # val_ranks = 1.0 - raw_valuation 负责反转
    return max(0.0, min(1.0, p))

# ============================================================
# 主流程
# ============================================================
def main():
    print("=" * 100)
    print("  Promise v4.1 赚钱力评分 · 9只ETF完整评分")
    print(f"  执行日期：{SCAN_DATE} | 数据截止：2026-05-22(本地) + 2026-05-27(实时)")
    print("=" * 100)

    # --------------------------------------------------
    # Phase 0: 数据完整性检查 (P0)
    # --------------------------------------------------
    print("\n## P0：数据完整性验证\n")
    print(f"{'ETF':<12} {'代码':<8} {'记录数':<8} {'日期范围':<30} {'最新价':<10} {'数据源':<12} {'状态'}")
    print("-" * 100)

    etf_ready = []
    missing_etfs = []

    for etf in TARGET_ETFS:
        code = etf["code"]
        name = etf["name"]
        kline = load_local_etf_data(code)

        if kline is None:
            print(f"{name:<12} {code:<8} {'N/A':<8} {'N/A':<30} {'N/A':<10} {'无本地文件':<12} {'x缺失'}")
            missing_etfs.append(etf)
            continue

        first_date = kline[0]["date"]
        last_date = kline[-1]["date"]
        total_records = len(kline)
        last_close = kline[-1]["close"]
        has_120d = total_records >= 120

        # 判断数据新鲜度（截止2026-05-22 vs 当前2026-05-27，差5天）
        days_stale = (datetime.strptime("2026-05-27", "%Y-%m-%d") - datetime.strptime(last_date, "%Y-%m-%d")).days

        status = "[OK]" if has_120d and days_stale <= 5 else "[WARN]"
        print(f"{name:<12} {code:<8} {total_records:<8} {first_date}~{last_date:<20} {last_close:<10.3f} {'本地JSON':<12} {status}")

        etf_ready.append({
            "etf": etf,
            "kline": kline,
            "name": name,
            "code": code,
            "last_close": last_close,
            "total_records": total_records,
            "last_date": last_date,
            "days_stale": days_stale,
        })

    # 创新药ETF 159992 缺失
    if missing_etfs:
        print(f"\n[WARN] 缺失ETF:")
        for m in missing_etfs:
            print(f"   {m['name']}({m['code']}) - 无本地数据文件")
        print(f"   → 替代方案：akshare fund_etf_hist_em 拉取（但当前网络受限）")
        print(f"   → 评分时标注为[数据不全]")

    # --------------------------------------------------
    # Phase 1: 从akshare获取实时数据
    # --------------------------------------------------
    print("\n## 实时数据拉取（akshare fund_etf_spot_em）\n")

    import akshare as ak
    import time

    spot_df = None
    for attempt in range(3):
        try:
            spot_df = ak.fund_etf_spot_em()
            print(f"  成功获取 {len(spot_df)} 只ETF实时数据")
            break
        except Exception as e:
            print(f"  尝试{attempt+1}失败: {e}")
            time.sleep(3)

    if spot_df is not None:
        # 提取每只ETF的主力净流入
        for etf in etf_ready:
            code = etf["code"]
            # Try to find by code (Index 0 is 代码)
            rows = spot_df[spot_df.iloc[:, 0] == code]
            if len(rows) > 0:
                r = rows.iloc[0]
                etf["spot_price"] = r.iloc[2]    # 最新价
                etf["amount"] = r.iloc[8]         # 成交额
                etf["main_net"] = r.iloc[19] if len(r) > 19 else 0  # 主力净流入
                etf["main_pct"] = r.iloc[20] if len(r) > 20 else 0  # 主力净占比
                etf["volume_today"] = r.iloc[7]   # 成交量
                # 实时PE? 不直接提供
                print(f"  {etf['name']:<12} {code:<8} spot={etf['spot_price']:<8.3f} 主力净流入={etf.get('main_net',0):<12.0f} 占比={etf.get('main_pct',0):<6.2f}%")
            else:
                print(f"  {etf['name']:<12} {code:<8} 未找到实时数据")
    else:
        print("  [WARN] 实时数据拉取失败，使用本地数据替代")

    # 对缺失的创新药ETF，尝试额外拉取
    for m in missing_etfs:
        if spot_df is not None:
            rows = spot_df[spot_df.iloc[:, 0] == m["code"]]
            if len(rows) > 0:
                r = rows.iloc[0]
                print(f"  {m['name']}({m['code']}): 实时数据可用 spot={r.iloc[2]:.3f}, amount={r.iloc[8]:.0f}")
                # 加入etf_ready
                etf_ready.append({
                    "etf": m,
                    "kline": None,
                    "name": m["name"],
                    "code": m["code"],
                    "last_close": float(r.iloc[2]),
                    "total_records": 0,
                    "last_date": "2026-05-27",
                    "days_stale": 0,
                    "spot_price": float(r.iloc[2]),
                    "amount": float(r.iloc[8]),
                    "main_net": float(r.iloc[19]) if len(r) > 19 else 0,
                    "main_pct": float(r.iloc[20]) if len(r) > 20 else 0,
                    "volume_today": float(r.iloc[7]),
                    "only_spot": True,
                })
                print(f"  → 已加入评分（仅实时数据，无K线，动量/量能/趋势得分标记为中性）")

    # --------------------------------------------------
    # Phase 2: 计算五维原始值
    # --------------------------------------------------
    print("\n## Phase 2：五维原始值计算\n")

    all_momentums = []
    all_volumes = []
    all_trends = []
    all_capitals = []
    all_valuations = []

    etf_data = []

    for etf in etf_ready:
        kline = etf.get("kline")
        code = etf["code"]
        name = etf["name"]

        # 如果没有K线数据（创新药ETF只有实时数据），用中性值
        if kline is None or len(kline) < LOOKBACK_3M:
            mom_raw = 0
            vol_raw = 1.0
            trend_raw = 0.5
            ma60_dev = 0
            cap_raw = score_capital(etf.get("main_net", 0), etf.get("main_pct", 0))
            index_code = etf["etf"]["index_code"]
            pe_data = INDEX_VALUATION.get(index_code, {})
            val_raw = score_valuation(pe_data.get("percentile"))
            print(f"  {name:<12} {code:<8} | K线不足使用中性值 (仅实时数据)")
        else:
            # 计算均线
            closes = [d["close"] for d in kline]
            ma20_list = calc_sma(kline, "close", 20)
            ma60_list = calc_sma(kline, "close", 60)
            ma120_list = calc_sma(kline, "close", 120)

            ma20 = ma20_list[-1]
            ma60 = ma60_list[-1]
            ma120 = ma120_list[-1]

            # 动量
            mom_raw = score_momentum(kline)

            # 量能
            vol_raw = score_volume(kline)

            # 趋势
            trend_raw, ma60_dev = score_trend(kline, ma20, ma60, ma120)

            # 资金
            cap_raw = score_capital(etf.get("main_net", 0), etf.get("main_pct", 0))

            # 估值 (用跟踪指数的PE分位)
            index_code = etf["etf"]["index_code"]
            pe_data = INDEX_VALUATION.get(index_code, {})
            val_raw = score_valuation(pe_data.get("percentile"))

            print(f"  {name:<12} {code:<8} | 动量={mom_raw:>6.2f}% 量能={vol_raw:>.3f} 趋势={trend_raw:.2f}({ma60_dev:>+5.1f}%) 资金={cap_raw:.2f} 估值={val_raw:.2f}")

        all_momentums.append(mom_raw)
        all_volumes.append(vol_raw)
        all_trends.append(trend_raw)
        all_capitals.append(cap_raw)
        all_valuations.append(val_raw)

        etf_data.append({
            "code": code,
            "name": name,
            "index_code": etf["etf"]["index_code"],
            "index_name": etf["etf"]["index_name"],
            "raw_momentum": mom_raw,
            "raw_volume": vol_raw,
            "raw_trend": trend_raw,
            "raw_capital": cap_raw,
            "raw_valuation": val_raw,
            "ma60_dev": ma60_dev if 'ma60_dev' in dir() else 0,
            "only_spot": etf.get("only_spot", False),
        })

    # 估值维度的PE分位数据展示
    print("\n  跟踪指数PE分位明细:")
    for d in etf_data:
        pe_data = INDEX_VALUATION.get(d["index_code"], {})
        pe = pe_data.get("current_pe", "N/A")
        pct = pe_data.get("percentile", "N/A")
        source = pe_data.get("source", "")
        pe_str = f"{pe:.0f}" if isinstance(pe, (int, float)) else "N/A"
        pct_str = f"{pct:.1f}%" if isinstance(pct, (int, float)) else "N/A"
        print(f"    {d['name']:<12} ({d['index_name']:<8}) PE={pe_str:<6} 分位={pct_str:<8} 来源={source}")

    # --------------------------------------------------
    # Phase 3: 排名映射 → 加权总分
    # --------------------------------------------------
    print("\n## Phase 3：加权评分\n")

    # 当前市场象限 = 震强 (strong_shock)
    quadrant = "strong_shock"
    weights = WEIGHT_MATRIX[quadrant]
    print(f"  市场象限：{quadrant} (震偏强)")
    print(f"  权重分配：动量={weights['momentum']} 量能={weights['volume']} 趋势={weights['trend']} 资金={weights['capital']} 估值={weights['valuation']}")
    print(f"  权重验证：总={sum(weights.values())}")

    # 排名映射
    mom_ranks = map_by_rank([d["raw_momentum"] for d in etf_data], reverse=True)
    vol_ranks = map_volume_to_score([d["raw_volume"] for d in etf_data])
    trend_ranks = [d["raw_trend"] for d in etf_data]  # 已是0-1
    cap_ranks = [d["raw_capital"] for d in etf_data]  # 已是0-1
    val_ranks = [1.0 - d["raw_valuation"] for d in etf_data]  # 反转：低PE=高分

    # 合成总分
    results = []
    for i, d in enumerate(etf_data):
        raw_scores = {
            "momentum": round(mom_ranks[i] * weights["momentum"], 1),
            "volume": round(vol_ranks[i] * weights["volume"], 1),
            "trend": round(trend_ranks[i] * weights["trend"], 1),
            "capital": round(cap_ranks[i] * weights["capital"], 1),
            "valuation": round(val_ranks[i] * weights["valuation"], 1),
        }
        total = round(sum(raw_scores.values()), 1)

        results.append({
            "code": d["code"],
            "name": d["name"],
            "index_name": d["index_name"],
            "total_score": total,
            "momentum": raw_scores["momentum"],
            "volume": raw_scores["volume"],
            "trend": raw_scores["trend"],
            "capital": raw_scores["capital"],
            "valuation": raw_scores["valuation"],
            "raw_momentum_pct": round(d["raw_momentum"], 2),
            "flag": "[仅实时数据]" if d["only_spot"] else "",
        })

    # 排序
    results.sort(key=lambda x: x["total_score"], reverse=True)
    for i, r in enumerate(results):
        r["rank"] = i + 1

    # --------------------------------------------------
    # Phase 4: 输出结果
    # --------------------------------------------------
    print("\n" + "=" * 120)
    print(f"  Promise v4.1 赚钱力评分 · 9只候选ETF评分排序")
    print(f"  市场象限：震偏强 (strong_shock) | 执行日期：{SCAN_DATE}")
    print("=" * 120)

    header = f"{'排名':<5} {'ETF名称':<12} {'代码':<8} {'总分':<7} {'动量':<6} {'量能':<6} {'趋势':<6} {'资金':<6} {'估值':<6} {'3月涨幅':<9} {'备注'}"
    print(header)
    print("-" * 120)

    for r in results:
        flag = r.get("flag", "")
        print(f"{r['rank']:<5} {r['name']:<12} {r['code']:<8} {r['total_score']:<7.1f} "
              f"{r['momentum']:<6.1f} {r['volume']:<6.1f} {r['trend']:<6.1f} "
              f"{r['capital']:<6.1f} {r['valuation']:<6.1f} "
              f"{r['raw_momentum_pct']:<+8.1f}% {flag}")

    print("-" * 120)

    # --------------------------------------------------
    # Phase 5: 推荐买入的2-3只
    # --------------------------------------------------
    print("\n## 买入推荐分析\n")

    # 过滤掉标记的ETF (仅实时数据)
    valid_results = [r for r in results if not r.get("flag")]

    # 推荐标准：
    # 1. 总分排名靠前
    # 2. 动量不极端过热
    # 3. 估值有安全边际或不极端高估
    # 4. 趋势良好
    recommendations = []

    for r in valid_results[:6]:  # 前6只中筛选
        issues = []
        merits = []

        # 估值判断
        index_code = None
        for etf in TARGET_ETFS:
            if etf["code"] == r["code"]:
                index_code = etf["index_code"]
                break
        pe_data = INDEX_VALUATION.get(index_code, {})
        percentile = pe_data.get("percentile")

        if percentile is not None:
            if percentile > 85:
                issues.append(f"估值过高(分位{percentile:.0f}%)")
            elif percentile < 30:
                merits.append(f"估值洼地(分位{percentile:.0f}%)")
            else:
                merits.append(f"估值适中(分位{percentile:.0f}%)")

        # 动量判断
        if r["raw_momentum_pct"] > 30:
            issues.append(f"短期涨幅过大({r['raw_momentum_pct']:.1f}%)")
        elif r["raw_momentum_pct"] < -15:
            issues.append(f"弱势({r['raw_momentum_pct']:.1f}%)")

        # 趋势判断
        if r["trend"] < weights["trend"] * 0.5:
            issues.append("趋势偏弱")

        # 评分
        r["merits"] = merits
        r["issues"] = issues

        rec_text = f"  {r['rank']}. {r['name']}({r['code']}) 总分={r['total_score']:.1f}"
        if merits:
            rec_text += f" | 优势: {' '.join(merits)}"
        if issues:
            rec_text += f" | 风险: {' '.join(issues)}"
        print(rec_text)

    # 最终推荐 (取总分最高 + 没有重大缺陷的)
    print("\n")
    print("-" * 80)
    print("  最终推荐买入（按优先顺序）：")
    print("-" * 80)

    # 选择逻辑：总分偏向估值合理+趋势向好
    # 优先推荐估值不极端、动量健康、趋势向上的
    candidates = []
    for r in valid_results:
        score = r["total_score"]
        # 惩罚估值过高
        index_code = None
        for etf in TARGET_ETFS:
            if etf["code"] == r["code"]:
                index_code = etf["index_code"]
                break
        pe_data = INDEX_VALUATION.get(index_code, {})
        percentile = pe_data.get("percentile")
        if percentile is not None and percentile > 85:
            score -= 3  # 估值过高惩罚
        candidates.append((score, r))

    candidates.sort(key=lambda x: x[0], reverse=True)

    for i, (score, r) in enumerate(candidates[:3]):
        idx = r["name"].find("ETF")
        prefix = f"  第{i+1}选择"
        print(f"\n  {prefix}：{r['name']} ({r['code']})")
        print(f"  +- 赚钱力总分：{r['total_score']:.1f}/100")
        print(f"  +- 动量得分：{r['momentum']:.1f}/30（近3月涨幅{r['raw_momentum_pct']:+.1f}%）")
        print(f"  +- 量能得分：{r['volume']:.1f}/23")
        print(f"  +- 趋势得分：{r['trend']:.1f}/19")
        print(f"  +- 资金得分：{r['capital']:.1f}/16")
        print(f"  +- 估值得分：{r['valuation']:.1f}/12")

        index_code = None
        for etf in TARGET_ETFS:
            if etf["code"] == r["code"]:
                index_code = etf["index_code"]
                break
        pe_data = INDEX_VALUATION.get(index_code, {})
        pe = pe_data.get("current_pe", "N/A")
        pct = pe_data.get("percentile", "N/A")
        pe_str = f"{pe:.0f}" if isinstance(pe, (int, float)) else "N/A"
        pct_str = f"{pct:.1f}%" if isinstance(pct, (int, float)) else "N/A"
        print(f"  +- 指数PE={pe_str} 分位={pct_str}")

    # 仓位建议
    print(f"\n{'='*80}")
    print(f"  仓位建议（震偏强，上限70% = 14,000元）")
    print(f"{'='*80}")
    print(f"  单只上限5,000元 | 每日最多1笔主动交易")
    print(f"  首笔建议：2,000-3,000元（建仓观察）")
    print(f"  6月1日窗口：14:50-14:55 手机APP操作")

    return results


if __name__ == "__main__":
    results = main()
