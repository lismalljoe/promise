#!/usr/bin/env python3
"""
Promise v4.0 回测引擎 — 全市场动态池子版（低内存版）
=====================================================
设计约束：4GB内存Windows 10 + WSL Ubuntu
解决：逐年加载数据，每年跑完存状态→释放内存→加载下一年
峰值内存：~15MB（1年数据 + 引擎状态）

核心原则：
  1. 回到2019-01-01，只使用当时已知的信息
  2. ETF池按实际成立时间动态增减（不存在的ETF不能交易）
  3. 每月运行赚钱力评分 → 精选池 → 三框架买卖
  4. 逐日检查逻辑止损和熔断
  5. 最终目标：6年累计赚钱，不是验证想法正确

数据格式：每年一个JSON文件，包含该年所有ETF的日线数据
  { "year": 2019,
    "etfs": { "sh510300": [日线数组], ... },
    "benchmark": [沪深300日线数组],
    "index_pe": { "000300": [PE数组], ... } }

运行方式：
  python3 回测引擎_v4.0.py --year=2019  # 单年
  python3 回测引擎_v4.0.py --all         # 全部7年

作者：Promise 投委会
版本：v4.3 进攻体系 · 2026-05-24
v4.3更新：值博率过滤器(长≥3.0/中≥2.0/短≥1.5)+五级熔断-32%底线+退出计划+牛市获利兑现+长仓时间考核
"""

import json
import math
import os
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional, Set
from enum import Enum


# ============================================================
# 配置
# ============================================================
START_DATE = "2019-01-02"      # 回测起始
END_DATE = "2026-05-22"        # 回测结束
INITIAL_CAPITAL = 20_000       # 初始资金
LOT_UNIT = 100                  # A股1手=100股
BENCHMARK_CODE = "510300"       # 基准：沪深300ETF（替代000300指数）
CASH_RESERVE_RATIO = 0.20      # 最低现金保留20%
TRANSACTION_COST = 0.0003      # 手续费+滑点 0.03%
STAMP_TAX = 0.0005             # 卖出印花税 0.05%（ETF免，个股有）

# 四象限仓位参数
QUADRANT_PARAMS = {
    "牛市": {"total_cap": 0.80, "long": 0.50, "mid": 0.30, "short": 0.20, "cash_min": 0.20},
    "震强": {"total_cap": 0.70, "long": 0.50, "mid": 0.20, "short": 0.20, "cash_min": 0.30},
    "震弱": {"total_cap": 0.60, "long": 0.40, "mid": 0.00, "short": 0.20, "cash_min": 0.40},
    "熊市": {"total_cap": 0.40, "long": 0.30, "mid": 0.00, "short": 0.10, "cash_min": 0.60},
}

# v4.3 值博率准入阈值 (长仓≥3.0 / 中仓≥2.0 / 短仓≥1.5)
VBR_THRESHOLD = {"长仓": 3.0, "中仓": 2.0, "短仓": 1.5}

# v4.3 五级熔断体系: (名称, 阈值, 动作, 冷却天数, 是否清仓)
MELTDOWN_LEVELS = [
    ("L1_关注", -0.10, "仅记录", 0, False),
    ("L2_预警", -0.15, "暂停短仓新买", 14, False),
    ("L3_限制", -0.22, "暂停所有新买+持仓每日复核", 30, False),
    ("L4_熔断", -0.28, "全清除长电", 30, True),
    ("L5_底线", -0.32, "全清含长电", 60, True),
]

# v4.3 牛市获利兑现: (涨幅阈值, 卖出比例)
BULL_TAKE_PROFIT = [(0.30, 0.33), (0.50, 0.33)]  # 涨30%卖1/3→涨50%再卖1/3

# v4.1 动态权重矩阵（韵衡修正版，四象限均归一化100，2026-05-23）
WEIGHT_MATRIX = {
    "牛市": {"momentum": 37, "volume": 26, "trend": 21, "capital": 11, "valuation": 5},
    "震强": {"momentum": 30, "volume": 23, "trend": 19, "capital": 16, "valuation": 12},
    "震弱": {"momentum": 23, "volume": 19, "trend": 18, "capital": 21, "valuation": 19},
    "熊市": {"momentum": 16, "volume": 16, "trend": 16, "capital": 26, "valuation": 26},
}

# v4.1 QDII调整系数（锦言设计，辩论后修改）
QDII_DISCOUNT = {
    "T1": {"momentum": 0.95, "volume": 0.95, "trend": 0.95, "capital": 0.80, "valuation": 0.85},  # 港股
    "T2": {"momentum": 0.90, "volume": 0.85, "trend": 0.90, "capital": 0.70, "valuation": 0.85},  # 美股
    "T3": {"momentum": 0.85, "volume": 0.80, "trend": 0.85, "capital": 0.65, "valuation": 0.80},  # 日欧
}

# v4.1 QDII分级（T1-T4）
QDII_TIER = {
    "513180": "T1", "159920": "T1", "510900": "T1",  # 港股
    "513100": "T2", "159941": "T2", "513500": "T2", "159612": "T2",  # 美股
    "513000": "T3", "513520": "T3", "513030": "T3", "513080": "T3",  # 日欧
    "513730": "T4", "513390": "T4", "513050": "T4",  # 排除
}


class MarketQuadrant(Enum):
    BULL = "牛市"
    STRONG_SHAKE = "震强"
    WEAK_SHAKE = "震弱"
    BEAR = "熊市"


class Framework(Enum):
    LONG = "长仓"
    MID = "中仓"
    SHORT = "短仓"


@dataclass
class ETFInfo:
    """ETF元信息"""
    code: str
    name: str
    index_code: str      # 跟踪指数代码
    category: str        # 宽基/行业/主题/跨境/商品
    sub_category: str
    listing_date: str    # 上市日期 YYYY-MM-DD
    fee_rate: float = 0.005


@dataclass
class DayBar:
    """单日K线"""
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    ma20: float = 0
    ma60: float = 0
    ma120: float = 0
    ma250: float = 0
    rsi14: float = 50
    pe: Optional[float] = None  # 指数PE（ETF自身无PE）


@dataclass
class Position:
    """单笔持仓"""
    etf_code: str
    framework: Framework
    shares: int           # 股数
    avg_cost: float       # 均价
    buy_date: str
    buy_reason: str       # 买入理由（用于逻辑止损）
    last_add_date: str    # 上次加仓日期
    target_shares: int    # 目标股数（长仓分批用）
    exit_plan: str = ""   # v4.3: 退出计划（什么条件下卖/预期持有多久/目标收益）


@dataclass
class Account:
    """账户状态"""
    cash: float
    positions: Dict[str, List[Position]] = field(default_factory=dict)
    total_value_history: List[Tuple[str, float]] = field(default_factory=list)
    trades: List[dict] = field(default_factory=list)

    @property
    def total_equity(self) -> float:
        """总权益 = 现金 + 持仓市值（需传入当前价格）"""
        return self.cash  # 需要外部加持仓市值

    def position_value(self, prices: Dict[str, float]) -> float:
        total = 0.0
        for code, positions in self.positions.items():
            price = prices.get(code, 0)
            for p in positions:
                total += p.shares * price
        return total

    def total_equity_with_prices(self, prices: Dict[str, float]) -> float:
        return self.cash + self.position_value(prices)


# ============================================================
# ETF 池定义（按实际上市时间）
# ============================================================
ETF_UNIVERSE = [
    # === 宽基 ===
    ETFInfo("510050", "上证50ETF", "000016", "宽基", "大盘", "2005-02-23", 0.0015),
    ETFInfo("510300", "沪深300ETF", "000300", "宽基", "大盘", "2012-05-28", 0.0015),
    ETFInfo("510500", "中证500ETF", "000905", "宽基", "中盘", "2013-03-15", 0.0015),
    ETFInfo("159915", "创业板ETF", "399006", "宽基", "成长", "2011-12-09", 0.0020),
    ETFInfo("159919", "沪深300ETF", "000300", "宽基", "大盘", "2012-05-07", 0.0015),
    ETFInfo("512100", "中证1000ETF", "000852", "宽基", "小盘", "2018-09-21", 0.0015),
    ETFInfo("588000", "科创50ETF", "000688", "宽基", "科创", "2020-11-16", 0.0015),
    ETFInfo("588050", "科创50易方达", "000688", "宽基", "科创", "2021-11-01", 0.0015),

    # === 行业 ===
    ETFInfo("512660", "军工ETF", "399967", "行业", "军工", "2016-08-08", 0.0020),
    ETFInfo("512690", "酒ETF", "399987", "行业", "消费", "2015-10-19", 0.0020),
    ETFInfo("512880", "证券ETF", "399975", "行业", "金融", "2016-09-27", 0.0020),
    ETFInfo("512010", "医药ETF", "000933", "行业", "医药", "2014-06-26", 0.0020),
    ETFInfo("512800", "银行ETF", "399986", "行业", "金融", "2017-09-18", 0.0020),
    ETFInfo("515030", "新能源车ETF", "930997", "行业", "新能源", "2020-03-11", 0.0020),
    ETFInfo("515790", "光伏ETF", "931151", "行业", "新能源", "2021-06-18", 0.0020),
    ETFInfo("515050", "5G通信ETF", "931079", "行业", "科技", "2020-02-20", 0.0020),
    ETFInfo("516880", "芯片ETF", "990001", "行业", "科技", "2021-03-09", 0.0020),
    ETFInfo("159996", "家电ETF", "930697", "行业", "消费", "2020-02-27", 0.0020),
    ETFInfo("159865", "养殖ETF", "930707", "行业", "农业", "2021-03-08", 0.0020),

    # === 主题 ===
    ETFInfo("510880", "红利ETF", "000015", "主题", "红利", "2006-09-26", 0.0020),
    ETFInfo("588200", "科创芯片ETF", "000685", "主题", "半导体", "2022-04-27", 0.0020),
    ETFInfo("159819", "人工智能ETF", "930713", "主题", "AI", "2020-02-20", 0.0020),
    ETFInfo("562500", "机器人ETF", "931233", "主题", "AI", "2022-08-18", 0.0020),
    ETFInfo("159869", "游戏ETF", "930901", "主题", "传媒", "2021-02-25", 0.0020),

    # === 跨境 ===
    ETFInfo("513100", "纳指ETF", "NDX", "跨境", "美股", "2015-05-25", 0.0060),
    ETFInfo("513180", "恒生科技ETF", "HSTECH", "跨境", "港股", "2021-06-18", 0.0050),
    ETFInfo("513050", "中概互联ETF", "930796", "跨境", "中概", "2017-02-23", 0.0060),

    # === 商品 ===
    ETFInfo("518880", "黄金ETF", "AU9999", "商品", "黄金", "2013-07-29", 0.0050),
]


def get_available_etfs(current_date: str) -> List[ETFInfo]:
    """返回当前日期已上市满1年的ETF（满足工具门槛）"""
    available = []
    cur = datetime.strptime(current_date, "%Y-%m-%d")
    for etf in ETF_UNIVERSE:
        listing = datetime.strptime(etf.listing_date, "%Y-%m-%d")
        days_since = (cur - listing).days
        if days_since >= 365:  # 成立满1年
            available.append(etf)
    return available


# ============================================================
# 市场象限判断（流动性优先）
# ============================================================
def determine_quadrant(
    date: str,
    hs300_data: List[DayBar],
    all_etf_data: Dict[str, List[DayBar]]
) -> MarketQuadrant:
    """
    流动性优先的三层判断：
    1. 流动性：全市场近5日均量 / 近60日均量
    2. 估值修正：沪深300 PE分位
    3. 趋势确认：近5日均价 vs MA60
    """
    if len(hs300_data) < 65:
        return MarketQuadrant.WEAK_SHAKE

    # 计算近5日和近60日均量（用沪深300成交额作为全市场流动性的代理）
    recent_5_vol = sum(b.volume for b in hs300_data[-5:]) / 5
    recent_60_vol = sum(b.volume for b in hs300_data[-65:-5]) / 60

    vol_ratio = recent_5_vol / recent_60_vol if recent_60_vol > 0 else 1.0

    if vol_ratio > 1.2:
        liquidity = "充裕"
    elif vol_ratio < 0.8:
        liquidity = "枯竭"
    else:
        liquidity = "正常"

    # 趋势：近5日均价 vs MA60
    recent_5_close = sum(b.close for b in hs300_data[-5:]) / 5
    ma60 = hs300_data[-1].ma60

    trend_up = recent_5_close > ma60

    # 估值修正：简易PE分位
    pe_override = None
    if hs300_data[-1].pe:
        recent_pes = [b.pe for b in hs300_data[-250:] if b.pe]
        if recent_pes:
            pe_low = min(recent_pes)
            pe_high = max(recent_pes)
            if pe_high > pe_low:
                pe_pct = (hs300_data[-1].pe - pe_low) / (pe_high - pe_low)
                if pe_pct > 0.85:
                    pe_override = "downgrade"  # PE太高，降一级
                elif pe_pct < 0.15:
                    pe_override = "no_bear"    # PE低位，不降熊市

    # 判定
    if liquidity == "充裕" and trend_up:
        quadrant = MarketQuadrant.BULL
    elif liquidity == "充裕" and not trend_up:
        quadrant = MarketQuadrant.STRONG_SHAKE
    elif liquidity == "正常" and trend_up:
        quadrant = MarketQuadrant.STRONG_SHAKE
    elif liquidity == "正常" and not trend_up:
        quadrant = MarketQuadrant.WEAK_SHAKE
    elif liquidity == "枯竭" and trend_up:
        quadrant = MarketQuadrant.WEAK_SHAKE
    else:  # 枯竭 + 向下
        quadrant = MarketQuadrant.BEAR

    # PE修正
    if pe_override == "downgrade" and quadrant == MarketQuadrant.BULL:
        quadrant = MarketQuadrant.STRONG_SHAKE
    if pe_override == "no_bear" and quadrant == MarketQuadrant.BEAR:
        quadrant = MarketQuadrant.WEAK_SHAKE

    return quadrant


# ============================================================
# 赚钱力评分（每月运行）
# ============================================================
def score_etf(
    etf_code: str,
    current_date: str,
    kline_data: List[DayBar],
    all_scores: Dict[str, float]  # 其他ETF的动量原始值，用于排名
) -> Dict:
    """对单只ETF评分，返回五维得分明细"""
    if len(kline_data) < 63:
        return None

    # 获取当前日期在kline中的索引
    cur_idx = None
    for i, bar in enumerate(kline_data):
        if bar.date <= current_date:
            cur_idx = i
        else:
            break
    if cur_idx is None or cur_idx < 63:
        return None

    # 动量：近3月(63交易日)涨跌幅
    close_now = kline_data[cur_idx].close
    close_3m_ago = kline_data[cur_idx - 63].close
    momentum_raw = (close_now - close_3m_ago) / close_3m_ago * 100

    # 量能：近1月(21日)量 / 近3月(63日)量
    vol_1m = sum(b.volume for b in kline_data[cur_idx - 20:cur_idx + 1]) / 21
    vol_3m = sum(b.volume for b in kline_data[cur_idx - 62:cur_idx + 1]) / 63
    vol_ratio = vol_1m / vol_3m if vol_3m > 0 else 1.0

    # 趋势
    ma20 = kline_data[cur_idx].ma20
    ma60 = kline_data[cur_idx].ma60
    ma120 = kline_data[cur_idx].ma120

    if close_now > ma20 > ma60 > ma120:
        trend_score = 20
    elif close_now > ma60:
        trend_score = 15
    elif close_now > ma120:
        trend_score = 10
    elif close_now > ma120 * 0.85:
        trend_score = 5
    else:
        trend_score = 0

    # 资金：回测中降权（历史资金流数据不全），用成交额变化替代
    capital_score = 8 if vol_ratio > 1.0 else 4  # 简化版

    # 估值：简易PE分位
    valuation_score = 5  # 默认中性
    if kline_data[cur_idx].pe:
        recent_pes = [b.pe for b in kline_data[max(0, cur_idx - 250):cur_idx + 1] if b.pe]
        if recent_pes and len(recent_pes) > 60:
            pe_low = min(recent_pes)
            pe_high = max(recent_pes)
            if pe_high > pe_low:
                pe_pct = (kline_data[cur_idx].pe - pe_low) / (pe_high - pe_low)
                if pe_pct < 0.2:
                    valuation_score = 10
                elif pe_pct < 0.4:
                    valuation_score = 7
                elif pe_pct < 0.6:
                    valuation_score = 4
                elif pe_pct < 0.8:
                    valuation_score = 2
                else:
                    valuation_score = 0

    # v4.2: 年化波动率（短仓用）
    if cur_idx >= 20:
        returns_20d = [(kline_data[i].close - kline_data[i-1].close) / kline_data[i-1].close
                       for i in range(cur_idx-19, cur_idx+1)]
        import numpy as np
        volatility = np.std(returns_20d) * np.sqrt(252) if returns_20d else 0
    else:
        volatility = 0

    return {
        "code": etf_code,
        "date": current_date,
        "momentum_raw": momentum_raw,
        "vol_ratio": vol_ratio,
        "close": close_now,
        "ma20": ma20,
        "ma60": ma60,
        "ma120": ma120,
        "volatility": volatility,
        "trend_score": trend_score,
        "capital_score": capital_score,
        "valuation_score": valuation_score,
    }


def rank_and_score_etfs(
    current_date: str,
    available_etfs: List[ETFInfo],
    all_kline_data: Dict[str, List[DayBar]],
    quadrant: str = "震弱",
) -> List[Dict]:
    """v4.1月度评分：动态权重+QDII调整"""
    raw_scores = []
    weights = WEIGHT_MATRIX.get(quadrant, WEIGHT_MATRIX["震弱"])

    for etf in available_etfs:
        kline = all_kline_data.get(etf.code, [])
        result = score_etf(etf.code, current_date, kline, {})
        if result:
            result["name"] = etf.name
            result["category"] = etf.category
            raw_scores.append(result)

    if not raw_scores:
        return []

    # 动量排名映射（百分位→原始分）
    momentums = [s["momentum_raw"] for s in raw_scores]
    sorted_mom = sorted(momentums, reverse=True)
    n = len(sorted_mom)

    for s in raw_scores:
        rank = sorted_mom.index(s["momentum_raw"])
        pct = rank / n

        # 动量原始分（0-30）
        if pct < 0.1: m_raw = 30
        elif pct < 0.2: m_raw = 24
        elif pct < 0.3: m_raw = 18
        elif pct < 0.5: m_raw = 9
        elif pct < 0.7: m_raw = 3
        else: m_raw = 0

        # 量能原始分（0-25）
        vr = s["vol_ratio"]
        if vr > 1.5: v_raw = 25
        elif vr > 1.2: v_raw = 18
        elif vr > 1.0: v_raw = 12
        elif vr > 0.8: v_raw = 6
        else: v_raw = 0

        # 趋势/资金/估值原始分
        t_raw = s["trend_score"]  # 0-20
        c_raw = s["capital_score"]  # 0-15
        val_raw = s["valuation_score"]  # 0-10

        # v4.1 动态权重加权
        s["momentum_score"] = m_raw * weights["momentum"] / 30
        s["volume_score"] = v_raw * weights["volume"] / 25
        s["trend_score"] = t_raw * weights["trend"] / 20
        s["capital_score"] = c_raw * weights["capital"] / 15
        s["valuation_score"] = val_raw * weights["valuation"] / 10

        # QDII调整
        qdii_tier = QDII_TIER.get(etf.code)
        if qdii_tier and qdii_tier in QDII_DISCOUNT:
            disc = QDII_DISCOUNT[qdii_tier]
            s["momentum_score"] *= disc["momentum"]
            s["volume_score"] *= disc["volume"]
            s["trend_score"] *= disc["trend"]
            s["capital_score"] *= disc["capital"]
            s["valuation_score"] *= disc["valuation"]
            s["qdii_tier"] = qdii_tier
            s["qdii_adjusted"] = True

        # T3/T4 不入池
        if qdii_tier in ("T3", "T4"):
            s["total_score"] = 0  # 不入排名
        else:
            s["total_score"] = s["momentum_score"] + s["volume_score"] + s["trend_score"] + s["capital_score"] + s["valuation_score"]

    # 排序
    raw_scores = [s for s in raw_scores if s["total_score"] > 0]
    raw_scores.sort(key=lambda x: x["total_score"], reverse=True)
    for i, s in enumerate(raw_scores):
        s["rank"] = i + 1

    return raw_scores


# ============================================================
# v4.3 值博率计算
# ============================================================
def value_bet_ratio(
    etf_code: str,
    current_date: str,
    kline_data: List[DayBar],
    framework: str = "中仓",
) -> float:
    """
    值博率 = 上行空间 / 下行风险

    上行空间: 近250日最高价 vs 当前价的距离（简化替代目标价）
    下行风险: 近60日最低价 vs 当前价的距离（简化替代止损位）

    阈值: 长仓≥3.0 / 中仓≥2.0 / 短仓≥1.5
    """
    if len(kline_data) < 250:
        return 0.0

    cur_idx = None
    for i, bar in enumerate(kline_data):
        if bar.date <= current_date:
            cur_idx = i
        else:
            break
    if cur_idx is None or cur_idx < 250:
        return 0.0

    close = kline_data[cur_idx].close
    if close <= 0:
        return 0.0

    # 上行空间: 近250日最高点 (用阻力位替代目标价)
    high_250 = max(b.high for b in kline_data[max(0,cur_idx-249):cur_idx+1])
    upside = (high_250 - close) / close if close > 0 else 0
    upside = max(upside, 0.02)  # 至少2%上行空间

    # 下行风险: 近60日最低点 (用支撑位替代止损位)
    low_60 = min(b.low for b in kline_data[max(0,cur_idx-59):cur_idx+1])
    downside = (close - low_60) / close if close > 0 else 0
    if downside <= 0:
        # 当前是最低价，用波动率估算下行
        if cur_idx >= 20:
            returns = [(kline_data[i].close - kline_data[i-1].close) / kline_data[i-1].close
                      for i in range(cur_idx-19, cur_idx+1) if kline_data[i-1].close > 0]
            if returns:
                downside = (sum((r - sum(returns)/len(returns))**2 for r in returns) / len(returns)) ** 0.5
                downside = max(downside, 0.01)
            else:
                downside = 0.02
        else:
            downside = 0.02

    vbr = upside / downside
    return round(vbr, 1)


# ============================================================
# 底部评分卡（仅长仓用）
# ============================================================
def bottom_score(
    etf_code: str,
    current_date: str,
    kline_data: List[DayBar],
) -> int:
    """五维底部评分，满分100，≥60可建长仓"""
    if len(kline_data) < 250:
        return 0

    cur_idx = None
    for i, bar in enumerate(kline_data):
        if bar.date <= current_date:
            cur_idx = i
        else:
            break
    if cur_idx is None or cur_idx < 250:
        return 0

    bar = kline_data[cur_idx]
    score = 0

    # 1. 估值(20分)：PE分位
    if bar.pe:
        recent_pes = [b.pe for b in kline_data[max(0,cur_idx-250):cur_idx+1] if b.pe]
        if recent_pes:
            pe_low, pe_high = min(recent_pes), max(recent_pes)
            if pe_high > pe_low:
                pe_pct = (bar.pe - pe_low) / (pe_high - pe_low)
                if pe_pct < 0.10: score += 20
                elif pe_pct < 0.20: score += 15
                elif pe_pct < 0.30: score += 10
                elif pe_pct < 0.50: score += 5

    # 2. 技术(20分)：RSI + MA偏离
    if hasattr(bar, 'rsi14') and bar.rsi14 < 25: score += 10
    elif hasattr(bar, 'rsi14') and bar.rsi14 < 35: score += 7
    elif hasattr(bar, 'rsi14') and bar.rsi14 < 45: score += 4

    if bar.ma250 > 0:
        dev = (bar.close - bar.ma250) / bar.ma250
        if dev < -0.15: score += 10
        elif dev < -0.05: score += 7
        elif dev < 0: score += 4

    # 3. 量价(20分)：缩量+回撤+时间
    vol_60d = sum(b.volume for b in kline_data[cur_idx-59:cur_idx+1]) / 60
    vol_5d = sum(b.volume for b in kline_data[cur_idx-4:cur_idx+1]) / 5
    vol_ratio = vol_5d / vol_60d if vol_60d > 0 else 1
    if vol_ratio < 0.4: score += 7
    elif vol_ratio < 0.6: score += 4
    elif vol_ratio < 0.8: score += 1

    high_250 = max(b.high for b in kline_data[max(0,cur_idx-249):cur_idx+1])
    drawdown = (bar.close - high_250) / high_250
    if drawdown < -0.50: score += 7
    elif drawdown < -0.35: score += 4
    elif drawdown < -0.20: score += 1

    # 下跌时间（简化为回撤持续时间）
    below_ma250_days = 0
    for b in reversed(kline_data[:cur_idx+1]):
        if b.close < b.ma250:
            below_ma250_days += 1
        else:
            break
    if below_ma250_days > 360: score += 6
    elif below_ma250_days > 180: score += 4
    elif below_ma250_days > 90: score += 2

    # 4. 资金(20分)：回测简化为成交量判断
    if vol_ratio > 1.2: score += 10
    elif vol_ratio > 1.0: score += 5
    if bar.close > bar.ma60: score += 5  # 趋势确认
    if bar.close > bar.ma20: score += 5

    # 5. 宏观(20分)：回测中简化，给基础分
    score += 10  # 基础政策分

    return score


# ============================================================
# 三框架操作逻辑
# ============================================================
def execute_long_framework(
    date: str,
    account: Account,
    scores: List[Dict],
    prices: Dict[str, float],
    quadrant: MarketQuadrant,
    all_kline_data: Dict[str, List[DayBar]],
):
    """长仓：底部评分≥60 + 值博率≥3.0 → 3批建仓（≥20交易日间隔）"""
    params = QUADRANT_PARAMS.get(quadrant.value, QUADRANT_PARAMS["震弱"])
    long_cap = INITIAL_CAPITAL * params["long"]
    max_single = INITIAL_CAPITAL * 0.25
    vbr_min = VBR_THRESHOLD["长仓"]

    # 筛选长仓候选
    candidates = []
    for s in scores:
        if s.get("rank", 99) <= 15 and s.get("valuation_score", 0) >= 4:
            code = s["code"]
            kline = all_kline_data.get(code, [])
            bs = bottom_score(code, date, kline)
            s["bottom_score"] = bs
            if bs >= 60:
                vbr = value_bet_ratio(code, date, kline, "长仓")
                s["vbr"] = vbr
                if vbr >= vbr_min:  # v4.3: 值博率过滤
                    candidates.append(s)

    candidates.sort(key=lambda x: (x.get("vbr", 0), x.get("bottom_score", 0)), reverse=True)

    for c in candidates[:2]:  # 最多2只长仓
        bs = c["bottom_score"]
        lot_price = c["close"] * 100
        if lot_price > 2500:
            continue

        target_value = min(long_cap * 0.5, max_single)  # 单只最多占长仓50%
        target_shares = int(target_value / lot_price / 100) * 100

        existing = account.positions.get(c["code"], [])
        existing_long = [p for p in existing if p.framework == Framework.LONG]

        if not existing_long:
            # 新建仓
            if bs >= 60:
                first_shares = int(target_shares * 0.33 / 100) * 100
                if first_shares >= 100:
                    cost = first_shares * lot_price / 100 * (1 + TRANSACTION_COST)
                    if account.cash >= cost:
                        account.cash -= cost
                        account.positions.setdefault(c["code"], []).append(
                            Position(c["code"], Framework.LONG, first_shares,
                                     lot_price / 100, date, f"底部评分{bs}分",
                                     date, target_shares)
                        )
                        account.trades.append({
                            "date": date, "action": "BUY", "framework": "长仓",
                            "code": c["code"], "shares": first_shares,
                            "price": lot_price / 100, "reason": f"试探仓 BS={bs}"
                        })
        else:
            # 已持有，检查加仓条件
            pos = existing_long[0]
            days_since = (datetime.strptime(date, "%Y-%m-%d") -
                         datetime.strptime(pos.last_add_date, "%Y-%m-%d")).days
            price_drop = lot_price / 100 < pos.avg_cost * 0.97 if pos.avg_cost > 0 else False

            if (days_since >= 20 or price_drop) and pos.shares < target_shares:
                if bs >= 70 and pos.shares < target_shares * 0.66:
                    add_shares = min(int(target_shares * 0.33 / 100) * 100,
                                    target_shares - pos.shares)
                elif bs >= 80 and pos.shares < target_shares:
                    add_shares = target_shares - pos.shares
                else:
                    add_shares = 0

                if add_shares >= 100:
                    cost = add_shares * lot_price / 100 * (1 + TRANSACTION_COST)
                    if account.cash >= cost:
                        account.cash -= cost
                        pos.shares += add_shares
                        pos.avg_cost = (pos.avg_cost * (pos.shares - add_shares) +
                                       lot_price / 100 * add_shares) / pos.shares
                        pos.last_add_date = date
                        account.trades.append({
                            "date": date, "action": "ADD", "framework": "长仓",
                            "code": c["code"], "shares": add_shares,
                            "price": lot_price / 100, "reason": f"加仓 BS={bs}"
                        })


def execute_mid_framework(
    date: str,
    account: Account,
    scores: List[Dict],
    prices: Dict[str, float],
    quadrant: MarketQuadrant,
):
    """中仓：赚钱力前5+>MA60+值博率≥2.0 → 一次性建仓。震弱/熊市空仓。"""
    if quadrant in [MarketQuadrant.WEAK_SHAKE, MarketQuadrant.BEAR]:
        # 强制空仓，清掉现有中仓
        for code, positions in list(account.positions.items()):
            mid_positions = [p for p in positions if p.framework == Framework.MID]
            for p in mid_positions:
                price = prices.get(code, p.avg_cost) if prices.get(code) else p.avg_cost
                account.cash += p.shares * price * (1 - TRANSACTION_COST)
                positions.remove(p)
                account.trades.append({
                    "date": date, "action": "SELL", "framework": "中仓",
                    "code": code, "shares": p.shares, "price": price,
                    "reason": "市场震弱/熊市，中仓强制空仓"
                })
        return

    params = QUADRANT_PARAMS.get(quadrant.value, QUADRANT_PARAMS["震弱"])
    mid_cap = INITIAL_CAPITAL * params["mid"]
    max_single = INITIAL_CAPITAL * 0.15
    vbr_min = VBR_THRESHOLD["中仓"]

    # 筛选中仓候选: 赚钱力前5 + 趋势确认 + 值博率≥2.0
    candidates = []
    for s in scores[:5]:
        if s.get("trend_score", 0) >= 15 and s.get("close", 0) > s.get("ma60", 0):
            code = s.get("code", "")
            kline = all_kline_data.get(code, []) if 'all_kline_data' in dir() else []
            vbr = value_bet_ratio(code, date, kline, "中仓") if kline else 0
            s["vbr"] = vbr
            if vbr >= vbr_min:
                candidates.append(s)

    if not candidates:
        return

    c = candidates[0]
    lot_price = c.get("close", 0) * 100
    if lot_price > 1000 or lot_price <= 0:
        return

    target_value = min(mid_cap * 0.5, max_single)
    target_shares = int(target_value / lot_price / 100) * 100

    existing = account.positions.get(c.get("code", ""), [])
    existing_mid = [p for p in existing if p.framework == Framework.MID]

    if not existing_mid and target_shares >= 100:
        cost = target_shares * lot_price / 100 * (1 + TRANSACTION_COST)
        if account.cash >= cost:
            account.cash -= cost
            account.positions.setdefault(c.get("code", ""), []).append(
                Position(c["code"], Framework.MID, target_shares,
                         lot_price / 100, date, f"赚钱力{c['rank']}名 趋势{c['trend_score']}分",
                         date, target_shares)
            )
            account.trades.append({
                "date": date, "action": "BUY", "framework": "中仓",
                "code": c["code"], "shares": target_shares,
                "price": lot_price / 100, "reason": f"赚钱力排名{c['rank']}"
            })


def check_logic_stops(
    date: str,
    account: Account,
    prices: Dict[str, float],
    scores: List[Dict],
    all_kline_data: Dict[str, List[DayBar]],
):
    """检查逻辑止损：买入理由不在则卖出"""
    score_map = {s["code"]: s for s in scores}

    for code, positions in list(account.positions.items()):
        for p in list(positions):
            price = prices.get(code, 0)
            if price <= 0:
                continue

            kline = all_kline_data.get(code, [])
            should_sell = False
            reason = ""

            if p.framework == Framework.LONG:
                # v4.3 长仓逻辑止损
                bs = bottom_score(code, date, kline)
                s = score_map.get(code)

                # 底部评分<30（非价格原因）
                if bs < 30:
                    should_sell = True
                    reason = f"底部评分降至{bs}分"

                # PE分位过高卖出
                if not should_sell and s and s.get("valuation_score", 10) <= 2:
                    should_sell = True
                    reason = "PE分位过高"

                # v4.3 长仓时间考核: 12月检视
                if not should_sell:
                    days_held = (datetime.strptime(date, "%Y-%m-%d") -
                                datetime.strptime(p.buy_date, "%Y-%m-%d")).days
                    profit_pct = (price - p.avg_cost) / p.avg_cost if p.avg_cost > 0 else 0
                    if days_held > 365 and profit_pct < 0 and bs >= 50:
                        pass  # 延期至24月，不卖
                    elif days_held > 730 and profit_pct < 0:
                        should_sell = True
                        reason = f"长仓24月硬线: 持有{days_held}天仍亏损{profit_pct*100:.1f}%"

                # v4.3 牛市获利兑现: 涨30%卖1/3, 涨50%再卖1/3
                if not should_sell:
                    profit_from_cost = (price - p.avg_cost) / p.avg_cost if p.avg_cost > 0 else 0
                    for threshold, sell_frac in BULL_TAKE_PROFIT:
                        if profit_from_cost >= threshold and p.shares > 100:
                            # 检查是否已在该阈值卖过
                            already_took = any(
                                f"涨{int(threshold*100)}%" in t.get("reason", "")
                                for t in account.trades
                                if t.get("code") == code and t.get("date") >= p.buy_date
                            )
                            if not already_took:
                                sell_shares = int(p.shares * sell_frac / 100) * 100
                                if sell_shares >= 100:
                                    account.cash += sell_shares * price * (1 - TRANSACTION_COST)
                                    p.shares -= sell_shares
                                    account.trades.append({
                                        "date": date, "action": "TAKE_PROFIT",
                                        "framework": "长仓", "code": code,
                                        "shares": sell_shares, "price": price,
                                        "reason": f"牛市兑现: 涨{int(threshold*100)}%卖{int(sell_frac*100)}%"
                                    })

            elif p.framework == Framework.MID:
                # 中仓逻辑止损：跌破MA60
                if kline and len(kline) > 0:
                    bar = kline[-1]
                    if bar.date <= date and price < bar.ma60:
                        should_sell = True
                        reason = "跌破MA60"
                s = score_map.get(code)
                if s and s.get("rank", 99) > 10:
                    should_sell = True
                    reason = f"赚钱力跌出前10(当前{s['rank']}名)"

            elif p.framework == Framework.SHORT:
                # 短仓逻辑止损：跌破网格下限-5%
                # 简化：价格跌破买入价15%
                if price < p.avg_cost * 0.85:
                    should_sell = True
                    reason = "短仓跌破止损线"

            if should_sell:
                sell_value = p.shares * price * (1 - TRANSACTION_COST)
                account.cash += sell_value
                positions.remove(p)
                account.trades.append({
                    "date": date, "action": "SELL",
                    "framework": p.framework.value,
                    "code": code, "shares": p.shares,
                    "price": price, "reason": reason
                })


def check_circuit_breaker(
    date: str,
    account: Account,
    prices: Dict[str, float],
    peak_equity: float,
    current_level: int = 0,
    cooling_days_left: int = 0,
    cooling_since: str = "",
) -> Tuple[bool, float, int, int, str]:
    """v4.3五级阶梯熔断-32%底线"""
    total = account.cash + account.position_value(prices)
    if total <= 0:
        return False, peak_equity, current_level, 0, ""

    peak_equity = max(peak_equity, total)
    drawdown = (total - peak_equity) / peak_equity if peak_equity > 0 else 0
    has_positions = any(len(pl) > 0 for pl in account.positions.values())

    # 冷却期检查
    if cooling_days_left > 0:
        dt = datetime.strptime(date, "%Y-%m-%d")
        cs = datetime.strptime(cooling_since, "%Y-%m-%d") if cooling_since else dt
        if (dt - cs).days < cooling_days_left:
            return False, peak_equity, current_level, cooling_days_left - 1, cooling_since
        else:
            # 冷却结束
            current_level = 0; cooling_days_left = 0; cooling_since = ""

    # 从高到低检查五级熔断
    for level_name, threshold, action, cooldown, do_liquidate in reversed(MELTDOWN_LEVELS):
        level_idx = MELTDOWN_LEVELS.index((level_name, threshold, action, cooldown, do_liquidate)) + 1
        if drawdown <= threshold and level_idx > current_level:
            if do_liquidate and has_positions:
                # 清仓
                for code, positions in list(account.positions.items()):
                    for p in list(positions):
                        price = prices.get(code, 0)
                        if price > 0:
                            account.cash += p.shares * price * (1 - TRANSACTION_COST)
                            positions.remove(p)
                peak_equity = account.cash
                account.trades.append({
                    "date": date, "action": f"MELTDOWN_{level_name}",
                    "reason": f"组合回撤{drawdown*100:.1f}%触发{level_name}({threshold*100:.0f}%) {action}"
                })
                return True, peak_equity, level_idx, cooldown, date
            elif not do_liquidate:
                # 记录但不操作
                account.trades.append({
                    "date": date, "action": f"WARN_{level_name}",
                    "reason": f"组合回撤{drawdown*100:.1f}%触发{level_name}({threshold*100:.0f}%) {action} 冷却{cooldown}日"
                })
                return False, peak_equity, level_idx, cooldown, date

    return False, peak_equity, current_level, cooling_days_left, cooling_since


# ============================================================
# 主循环
# ============================================================
def run_backtest(all_kline_data: Dict[str, List[DayBar]],
                 benchmark_data: List[DayBar]) -> Dict:
    """
    主回测循环：逐月运行
    """
    account = Account(cash=INITIAL_CAPITAL)
    peak_equity = INITIAL_CAPITAL
    melt_level = 0; melt_cooling = 0; melt_since = ""

    # 收集所有日期
    all_dates = set()
    for kline in all_kline_data.values():
        for bar in kline:
            all_dates.add(bar.date)
    all_dates = sorted(all_dates)
    all_dates = [d for d in all_dates if START_DATE <= d <= END_DATE]

    # 按年分组
    years = sorted(set(d.split("-")[0] for d in all_dates))

    monthly_results = []
    annual_results = []
    daily_equity = []

    current_month = None
    monthly_scores = []

    for i, date in enumerate(all_dates):
        # 获取当日价格
        prices = {}
        for code, kline in all_kline_data.items():
            for bar in kline:
                if bar.date == date:
                    prices[code] = bar.close
                    break

        # 记录每日净值
        equity = account.cash + account.position_value(prices)
        daily_equity.append((date, equity))

        # v4.3 五级熔断检查
        melted, peak_equity, melt_level, melt_cooling, melt_since = check_circuit_breaker(
            date, account, prices, peak_equity, melt_level, melt_cooling, melt_since)
        if melted:
            print(f"  [MELT] {date}")

        # 检查逻辑止损（每日）
        if monthly_scores:
            check_logic_stops(date, account, prices, monthly_scores, all_kline_data)

        # 每月首周日运行评分+操作
        dt = datetime.strptime(date, "%Y-%m-%d")
        month_key = f"{dt.year}-{dt.month:02d}"

        if month_key != current_month:
            # 新月开始，运行月度评估
            current_month = month_key

            # 市场象限
            hs300 = all_kline_data.get("sh000300", [])
            quadrant = determine_quadrant(date, hs300, all_kline_data)

            # 获取当时可用的ETF
            available = get_available_etfs(date)

            # 赚钱力评分(v4.1动态权重)
            scores = rank_and_score_etfs(date, available, all_kline_data, quadrant.value)
            monthly_scores = scores

            # 执行三框架
            execute_long_framework(date, account, scores, prices, quadrant, all_kline_data)
            execute_mid_framework(date, account, scores, prices, quadrant)

            # 记录月度结果
            long_positions = []
            mid_positions = []
            short_positions = []
            for code, positions in account.positions.items():
                for p in positions:
                    pv = p.shares * prices.get(code, 0)
                    if p.framework == Framework.LONG:
                        long_positions.append((code, pv))
                    elif p.framework == Framework.MID:
                        mid_positions.append((code, pv))
                    else:
                        short_positions.append((code, pv))

            monthly_results.append({
                "date": date,
                "month": month_key,
                "quadrant": quadrant.value,
                "equity": equity,
                "cash": account.cash,
                "positions_value": equity - account.cash,
                "top5_scores": [(s["code"], s["name"], s["total_score"]) for s in scores[:5]],
                "pool_size": len(scores),
                "num_available": len(available),
                "n_trades_this_month": len([t for t in account.trades
                                           if t["date"].startswith(month_key)]),
            })

    # ============================================================
    # 计算年度收益和波动率
    # ============================================================
    for year in years:
        year_equities = [(d, e) for d, e in daily_equity if d.startswith(year)]
        if len(year_equities) < 2:
            continue

        start_eq = year_equities[0][1]
        end_eq = year_equities[-1][1]
        year_return = (end_eq - start_eq) / start_eq if start_eq > 0 else 0

        # 年化波动率（日波动率 * sqrt(252)）
        daily_returns = []
        for i in range(1, len(year_equities)):
            r = (year_equities[i][1] - year_equities[i-1][1]) / year_equities[i-1][1]
            daily_returns.append(r)
        if daily_returns:
            std_daily = (sum((r - sum(daily_returns)/len(daily_returns))**2
                           for r in daily_returns) / len(daily_returns)) ** 0.5
            annual_vol = std_daily * math.sqrt(252)
        else:
            annual_vol = 0

        # 基准收益
        bm_year = [(d, e) for d, e in zip(
            [b.date for b in benchmark_data],
            [b.close for b in benchmark_data]
        ) if d.startswith(year)]
        bm_return = 0
        if len(bm_year) >= 2:
            bm_return = (bm_year[-1][1] - bm_year[0][1]) / bm_year[0][1]

        annual_results.append({
            "year": year,
            "return": year_return,
            "volatility": annual_vol,
            "sharpe": year_return / annual_vol if annual_vol > 0 else 0,
            "benchmark_return": bm_return,
            "alpha": year_return - bm_return,
            "end_equity": end_eq,
            "n_trades": len([t for t in account.trades if t["date"][:4] == year]),
        })

    # ============================================================
    # 全周期统计
    # ============================================================
    total_return = (daily_equity[-1][1] - INITIAL_CAPITAL) / INITIAL_CAPITAL
    all_daily_returns = []
    for i in range(1, len(daily_equity)):
        r = (daily_equity[i][1] - daily_equity[i-1][1]) / daily_equity[i-1][1]
        all_daily_returns.append(r)
    std_all = (sum((r - sum(all_daily_returns)/len(all_daily_returns))**2
                   for r in all_daily_returns) / len(all_daily_returns)) ** 0.5
    total_vol = std_all * math.sqrt(252)

    # 最大回撤
    max_dd = 0
    peak = INITIAL_CAPITAL
    for _, eq in daily_equity:
        peak = max(peak, eq)
        dd = (eq - peak) / peak
        max_dd = min(max_dd, dd)

    # 基准全程
    bm_start = benchmark_data[0].close if benchmark_data else 1
    bm_end = benchmark_data[-1].close if benchmark_data else 1
    bm_total_return = (bm_end - bm_start) / bm_start if bm_start > 0 else 0

    # 滚动6年检查
    rolling_6y = []
    for i, (date, eq) in enumerate(daily_equity):
        six_years_ago = (datetime.strptime(date, "%Y-%m-%d") -
                        timedelta(days=365*6)).strftime("%Y-%m-%d")
        start_eq = None
        for d, e in daily_equity:
            if d >= six_years_ago:
                start_eq = e
                break
        if start_eq and start_eq > 0:
            r6 = (eq - start_eq) / start_eq
            rolling_6y.append((date, r6))

    return {
        "config": {
            "start": START_DATE, "end": END_DATE,
            "initial_capital": INITIAL_CAPITAL,
        },
        "annual": annual_results,
        "total": {
            "return": total_return,
            "volatility": total_vol,
            "sharpe": total_return / total_vol if total_vol > 0 else 0,
            "max_drawdown": max_dd,
            "benchmark_return": bm_total_return,
            "alpha": total_return - bm_total_return,
            "n_trades": len(account.trades),
            "final_equity": daily_equity[-1][1] if daily_equity else INITIAL_CAPITAL,
        },
        "rolling_6y": {
            "min": min(r for _, r in rolling_6y) if rolling_6y else 0,
            "max": max(r for _, r in rolling_6y) if rolling_6y else 0,
            "negative_periods": sum(1 for _, r in rolling_6y if r < 0),
            "total_periods": len(rolling_6y),
        },
        "trades": account.trades,
        "monthly_pool_snapshots": monthly_results[:10],  # 前10个月快照作为样本
        "daily_equity_sample": daily_equity[::20],  # 每20个交易日采样
    }


# ============================================================
# 报告生成
# ============================================================
def print_report(results: Dict):
    """打印回测报告"""
    print("\n" + "=" * 80)
    print("  Promise v4.0 回测报告 · 全市场动态池子版")
    print("=" * 80)
    print(f"  回测区间: {results['config']['start']} → {results['config']['end']}")
    print(f"  初始资金: {results['config']['initial_capital']:,}")

    print("\n   年度收益")
    print(f"  {'年份':<6} {'收益率':>8} {'波动率':>8} {'夏普':>6} {'基准':>8} {'超额':>8} {'交易':>5} {'期末':>10}")
    print("  " + "-" * 75)
    for a in results["annual"]:
        print(f"  {a['year']:<6} {a['return']*100:>7.1f}% {a['volatility']*100:>7.1f}% "
              f"{a['sharpe']:>5.2f} {a['benchmark_return']*100:>7.1f}% "
              f"{a['alpha']*100:>7.1f}% {a['n_trades']:>5} {a['end_equity']:>9,.0f}")

    t = results["total"]
    print(f"\n   全周期统计")
    print(f"  累计收益:    {t['return']*100:+.1f}%")
    print(f"  年化波动率:  {t['volatility']*100:.1f}%")
    print(f"  夏普比率:    {t['sharpe']:.2f}")
    print(f"  最大回撤:    {t['max_drawdown']*100:.1f}%")
    print(f"  基准收益:    {t['benchmark_return']*100:+.1f}%  (沪深300)")
    print(f"  超额收益:    {t['alpha']*100:+.1f}%")
    print(f"  总交易次数:  {t['n_trades']}")
    print(f"  期末权益:    {t['final_equity']:,.0f}")

    r6 = results["rolling_6y"]
    print(f"\n   6年必赚检查")
    print(f"  滚动6年最低收益: {r6['min']*100:+.1f}%")
    print(f"  滚动6年最高收益: {r6['max']*100:+.1f}%")
    print(f"  负收益时段:      {r6['negative_periods']}/{r6['total_periods']}")
    passed = " 通过" if r6['min'] > 0 else " 未通过"
    print(f"  6年必赚检验:     {passed}")

    print(f"\n   池子变化 (前10个月)")
    for snap in results["monthly_pool_snapshots"]:
        top5 = ", ".join(f"{s[1]}({s[2]}分)" for s in snap["top5_scores"][:3])
        print(f"  {snap['month']} | {snap['quadrant']:<4} | 可用{snap['num_available']}只 | "
              f"评分{snap['pool_size']}只 | Top3: {top5}")


# ============================================================
# 逐年执行模块（低内存版）
# ============================================================

def load_year_data(year: int, data_dir: str) -> Optional[Dict]:
    """
    加载单年数据。返回格式：
    {
      "etfs": { "sh510300": [DayBar列表], ... },
      "benchmark": [DayBar列表],
      "index_pe": { "000300": [{"date":"...", "pe":...}], ... }
    }
    内存：~2-3MB/年
    """
    filepath = os.path.join(data_dir, f"year_{year}.json")
    if not os.path.exists(filepath):
        print(f"   数据文件不存在: {filepath}")
        return None

    print(f"   加载 {year} 年数据...", end=" ")
    with open(filepath, 'r', encoding='utf-8') as f:
        raw = json.load(f)

    # 加载前一年最后63天作为预热（跨年数据连续性）
    prev_year_data = None
    prev_filepath = os.path.join(data_dir, f"year_{year-1}.json")
    if os.path.exists(prev_filepath):
        with open(prev_filepath, 'r', encoding='utf-8') as f:
            prev_year_data = json.load(f)

    # 转换为DayBar对象
    data = {"etfs": {}, "benchmark": [], "index_pe": {}}

    for code, bars in raw.get("etfs", {}).items():
        data["etfs"][code] = []
        for b in bars:
            data["etfs"][code].append(DayBar(
                date=b["date"], open=b["open"], high=b["high"],
                low=b["low"], close=b["close"], volume=b["volume"],
                amount=b.get("amount", 0), ma20=b.get("ma20", 0),
                ma60=b.get("ma60", 0), ma120=b.get("ma120", 0),
                ma250=b.get("ma250", 0), rsi14=b.get("rsi14", 50),
                pe=b.get("pe")
            ))

    for b in raw.get("benchmark", []):
        data["benchmark"].append(DayBar(
            date=b["date"], open=b["open"], high=b["high"],
            low=b["low"], close=b["close"],
            volume=b.get("volume", 0), amount=b.get("amount", 0),
            ma20=b.get("ma20", 0), ma60=b.get("ma60", 0),
            ma120=b.get("ma120", 0), ma250=b.get("ma250", 0),
            pe=b.get("pe")
        ))

    # 跨年预热：前一年最后250天数据前置插入（bottom_score需250天，普通评分需63天）
    if prev_year_data:
        for code in data["etfs"]:
            if code in prev_year_data.get("etfs", {}):
                warmup_bars = []
                for b in prev_year_data["etfs"][code][-250:]:
                    if b["date"] < raw["etfs"][code][0]["date"]:  # 只取当前年之前的数据
                        warmup_bars.append(DayBar(
                            date=b["date"], open=b["open"], high=b["high"],
                            low=b["low"], close=b["close"], volume=b["volume"],
                            amount=b.get("amount", 0), ma20=b.get("ma20", 0),
                            ma60=b.get("ma60", 0), ma120=b.get("ma120", 0),
                            ma250=b.get("ma250", 0), rsi14=b.get("rsi14", 50),
                            pe=b.get("pe")
                        ))
                data["etfs"][code] = warmup_bars + data["etfs"][code]
        # 预热基准
        warmup_bm = []
        for b in prev_year_data.get("benchmark", [])[-250:]:
            if b["date"] < raw["benchmark"][0]["date"] if raw.get("benchmark") else True:
                warmup_bm.append(DayBar(
                    date=b["date"], open=b["open"], high=b["high"],
                    low=b["low"], close=b["close"],
                    volume=b.get("volume", 0), amount=b.get("amount", 0),
                    ma20=b.get("ma20", 0), ma60=b.get("ma60", 0),
                    ma120=b.get("ma120", 0), ma250=b.get("ma250", 0),
                    pe=b.get("pe")
                ))
        data["benchmark"] = warmup_bm + data["benchmark"]

    for code, pe_list in raw.get("index_pe", {}).items():
        data["index_pe"][code] = pe_list

    # PE注入：仅当index_pe有数据时才覆盖（否则保留注入PE数据.py写入的值）
    if raw.get("index_pe"):
        for etf_code, bars in data["etfs"].items():
            for etf_info in ETF_UNIVERSE:
                if etf_info.code == etf_code:
                    pe_data = data["index_pe"].get(etf_info.index_code, [])
                    if pe_data:
                        pe_map = {p["date"]: p["pe"] for p in pe_data}
                        for bar in bars:
                            bar.pe = pe_map.get(bar.date)
                    break

    n_bars = sum(len(b) for b in data["etfs"].values())
    print(f"{n_bars}条K线 ")
    return data


def save_year_state(year: int, account: Account, peak_equity: float, data_dir: str):
    """保存年末状态，用于下一年继承"""
    state = {
        "year": year,
        "cash": account.cash,
        "peak_equity": peak_equity,
        "positions": {},
        "trade_count": len(account.trades),
    }
    for code, positions in account.positions.items():
        state["positions"][code] = [
            {
                "shares": p.shares,
                "avg_cost": p.avg_cost,
                "framework": p.framework.value,
                "buy_date": p.buy_date,
                "buy_reason": p.buy_reason,
                "last_add_date": p.last_add_date,
                "target_shares": p.target_shares,
            }
            for p in positions
        ]

    filepath = os.path.join(data_dir, f"state_{year}.json")
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    print(f"   保存年末状态 → {filepath}")


def load_year_state(year: int, data_dir: str) -> Optional[Tuple[Account, float]]:
    """加载上年状态"""
    prev_year = year - 1
    filepath = os.path.join(data_dir, f"state_{prev_year}.json")
    if not os.path.exists(filepath):
        return None

    with open(filepath, 'r', encoding='utf-8') as f:
        state = json.load(f)

    account = Account(cash=state["cash"])
    for code, pos_list in state["positions"].items():
        account.positions[code] = []
        for p in pos_list:
            framework = {"长仓": Framework.LONG, "中仓": Framework.MID, "短仓": Framework.SHORT}[p["framework"]]
            account.positions[code].append(Position(
                code, framework, p["shares"], p["avg_cost"],
                p["buy_date"], p["buy_reason"], p["last_add_date"], p["target_shares"]
            ))

    peak = state.get("peak_equity", INITIAL_CAPITAL)
    return account, peak


# ============================================================
# 投委会验证（每笔交易必须通过锦言→盈丰→韵衡三道检查）
# ============================================================
def verify_committee_trades(
    pending_trades: List[dict],
    account: Account,
    prices: Dict[str, float],
    quadrant: MarketQuadrant,
    date: str,
    all_monthly: List[dict]
) -> List[dict]:
    """投委会三方验证，返回通过验证的交易列表"""
    verified = []
    params = QUADRANT_PARAMS[quadrant.value]

    for trade in pending_trades:
        committee_checks = {"锦言": True, "盈丰": True, "韵衡": True}
        reject_reasons = []

        #  锦言验证：评分/排名/底部评分 
        if trade["type"] == "BUY_LONG":
            if "BS=" not in trade["reason"]:
                committee_checks["锦言"] = False
                reject_reasons.append("锦言: 长仓缺少底部评分验证")
        elif trade["type"] == "BUY_MID":
            if "排名" not in trade["reason"]:
                committee_checks["锦言"] = False
                reject_reasons.append("锦言: 中仓缺少赚钱力排名验证")
        elif trade["type"] == "BUY_SHORT":
            pass  # 短仓网格自动通过

        #  盈丰验证：手数为整百/仓位不超限/金额够 
        trade_shares = trade["shares"]
        if trade_shares % 100 != 0 or trade_shares < 100:
            committee_checks["盈丰"] = False
            reject_reasons.append(f"盈丰: 手数{trade_shares}不是100的整数倍")

        trade_value = trade_shares * trade["price"]
        if trade_value / INITIAL_CAPITAL > 0.25:
            committee_checks["盈丰"] = False
            reject_reasons.append(f"盈丰: 单只仓位{ trade_value/INITIAL_CAPITAL*100:.1f}%超过25%上限")

        if account.cash < trade["cost"]:
            committee_checks["盈丰"] = False
            reject_reasons.append(f"盈丰: 现金不足 (需{trade['cost']:.0f} 有{account.cash:.0f})")

        #  韵衡验证：总仓位/回撤/现金保留 
        total_eq = account.cash + account.position_value(prices)
        current_positions = account.position_value(prices)
        new_positions = current_positions + trade_value
        if new_positions / total_eq > params["total_cap"]:
            committee_checks["韵衡"] = False
            reject_reasons.append(f"韵衡: 总仓位将达{new_positions/total_eq*100:.1f}%，超{params['total_cap']*100:.0f}%上限")

        cash_after = account.cash - trade["cost"]
        if cash_after / total_eq < params["cash_min"]:
            committee_checks["韵衡"] = False
            reject_reasons.append(f"韵衡: 现金将降至{cash_after/total_eq*100:.1f}%，低于{params['cash_min']*100:.0f}%底线")

        #  记录 
        all_ok = all(committee_checks.values())
        verifier = "".join(k for k, v in committee_checks.items() if v)
        if not all_ok:
            verifier += " " + " | ".join(reject_reasons)

        all_monthly.append({
            "date": date, "type": "VERIFY",
            "trade": f"{trade['type']} {trade['code']} {trade['shares']}股",
            "result": "通过" if all_ok else "否决",
            "detail": verifier + (" | " + " | ".join(reject_reasons) if reject_reasons else ""),
            "committee_checks": committee_checks,
        })

        if all_ok:
            verified.append(trade)

    return verified


def execute_verified_trade(trade: dict, account: Account, date: str, all_monthly: List[dict]):
    """执行通过投委会验证的交易"""
    code = trade["code"]
    price = trade["price"]
    shares = trade["shares"]
    cost = shares * price * (1 + TRANSACTION_COST)

    account.cash -= cost

    if trade["type"] == "BUY_LONG":
        framework = Framework.LONG
        target = int(shares * 3 / 100) * 100
    elif trade["type"] == "BUY_SHORT":
        framework = Framework.SHORT
        target = shares
    else:
        framework = Framework.MID
        target = shares

    pos = Position(code, framework, shares, price, date,
                 trade["reason"], date, target)
    # v4.2: 短仓网格参数
    if trade["type"] == "BUY_SHORT":
        pos.grid_low = trade.get("grid_low", price * 0.975)
        pos.grid_high = trade.get("grid_high", price * 1.025)
        pos.grid_stop = trade.get("grid_stop", price * 0.95)
    account.positions.setdefault(code, []).append(pos)
    account.trades.append({
        "date": date, "action": "BUY",
        "framework": framework.value,
        "code": code, "shares": shares,
        "price": price, "reason": trade["reason"],
        "committee_verified": True,
    })
    all_monthly.append({
        "date": date, "type": "EXECUTE",
        "trade": f"BUY {code} {shares}股 @{price:.3f}",
        "result": "已执行", "detail": trade["reason"],
    })


def run_year(year: int, data_dir: str, prev_results: Optional[Dict] = None) -> Dict:
    """
    运行单年回测

    prev_results: 上年结果（含account状态和累计统计）
    返回：今年结果 + 累计统计
    """
    # 加载数据
    data = load_year_data(year, data_dir)
    if not data:
        return prev_results or {}

    # 继承上年状态或初始化
    if prev_results and prev_results.get("account"):
        account = prev_results["account"]
        peak_equity = prev_results.get("peak_equity", INITIAL_CAPITAL)
        melt_level = prev_results.get("melt_level", 0)
        melt_cooling = prev_results.get("melt_cooling", 0)
        melt_since = prev_results.get("melt_since", "")
        all_trades = prev_results.get("all_trades", [])
        all_monthly = prev_results.get("all_monthly", [])
        all_daily_eq = prev_results.get("all_daily_eq", [])
    else:
        account = Account(cash=INITIAL_CAPITAL)
        peak_equity = INITIAL_CAPITAL
        melt_level = 0; melt_cooling = 0; melt_since = ""
        all_trades = []
        all_monthly = []
        all_daily_eq = []

    # 年度统计
    year_start_equity = None
    year_daily_returns = []
    current_month = None
    monthly_scores = []

    # 收集当年所有交易日
    all_dates = set()
    for bars in data["etfs"].values():
        for b in bars:
            if str(year) in b.date:
                all_dates.add(b.date)
    for b in data["benchmark"]:
        if str(year) in b.date:
            all_dates.add(b.date)
    all_dates = sorted(all_dates)

    print(f"   运行 {year} 年 ({len(all_dates)}个交易日)...")

    for i, date in enumerate(all_dates):
        # 进度条
        if i % 50 == 0 and i > 0:
            print(f"    ... {i}/{len(all_dates)} ({i*100//len(all_dates)}%)")

        # 获取当日价格
        prices = {}
        for code, bars in data["etfs"].items():
            for b in bars:
                if b.date == date:
                    prices[code] = b.close
                    break

        # 年初净值
        if year_start_equity is None:
            year_start_equity = account.cash + account.position_value(prices)

        # 记录日净值
        equity = account.cash + account.position_value(prices)
        all_daily_eq.append((date, equity))

        # v4.3 五级熔断检查
        melted, peak_equity, melt_level, melt_cooling, melt_since = check_circuit_breaker(
            date, account, prices, peak_equity, melt_level, melt_cooling, melt_since)
        if melted:
            print(f"  [MELT] {date}")

        # 每日逻辑止损检查
        if monthly_scores:
            check_logic_stops(date, account, prices, monthly_scores, data["etfs"])

        # v4.2 短仓网格日检
        for code, positions in list(account.positions.items()):
            for p in list(positions):
                if p.framework == Framework.SHORT:
                    price = prices.get(code, 0)
                    if price <= 0: continue
                    grid_low = getattr(p, 'grid_low', p.avg_cost * 0.975)
                    grid_high = getattr(p, 'grid_high', p.avg_cost * 1.025)
                    grid_stop = getattr(p, 'grid_stop', p.avg_cost * 0.95)
                    if price >= grid_high:
                        account.cash += p.shares * price * (1 - TRANSACTION_COST)
                        account.trades.append({"date": date, "action": "SELL_SHORT_GRID",
                            "code": code, "shares": p.shares, "price": price,
                            "reason": f"网格止盈 {price:.3f}>={grid_high:.3f}"})
                        positions.remove(p)
                    elif price <= grid_stop:
                        account.cash += p.shares * price * (1 - TRANSACTION_COST)
                        account.trades.append({"date": date, "action": "SELL_SHORT_STOP",
                            "code": code, "shares": p.shares, "price": price,
                            "reason": f"网格止损 {price:.3f}<={grid_stop:.3f}"})
                        positions.remove(p)

        #
        # 每月首周日：评分+投委会验证+执行
        # 
        dt = datetime.strptime(date, "%Y-%m-%d")
        month_key = f"{dt.year}-{dt.month:02d}"
        hs300_bars = data["benchmark"]

        if month_key != current_month and dt.day <= 7 and len(hs300_bars) >= 63:
            current_month = month_key

            #  锦言：市场象限+评分+精选池 
            hs300_bars = data["benchmark"]
            quadrant = determine_quadrant(date, hs300_bars, data["etfs"])
            available = get_available_etfs(date)
            scores = rank_and_score_etfs(date, available, data["etfs"], quadrant.value)
            monthly_scores = scores

            #  锦言：标注底部评分 
            for s in scores:
                s["bottom_score"] = bottom_score(
                    s["code"], date,
                    data["etfs"].get(s["code"], [])
                )

            # v4.2 条件式冷却检查：熔断后禁止新买入，等象限恢复至震强以上
            if melt_cooling and quadrant in [MarketQuadrant.BULL, MarketQuadrant.STRONG_SHAKE]:
                melt_cooling = False  # 冷却解除

            #  盈丰：生成待验证交易列表
            pending = []
            if not melt_cooling:
                # 长仓候选
                long_candidates = [s for s in scores
                                 if s["rank"] <= 15
                                 and s.get("bottom_score", 0) >= 60]
                long_candidates.sort(key=lambda x: x.get("bottom_score", 0), reverse=True)
                for s in long_candidates[:2]:
                    lot_price = s["close"] * 100
                    if lot_price <= 2500:
                        target_v = min(INITIAL_CAPITAL * QUADRANT_PARAMS[quadrant.value]["long"] * 0.5,
                                      INITIAL_CAPITAL * 0.25)
                        target_lots = max(1, int(target_v / lot_price))
                        target_sh = target_lots * 100
                        existing = account.positions.get(s["code"], [])
                        has_long = any(p.framework == Framework.LONG for p in existing)
                        if not has_long and target_sh >= 100:
                            first_lots = max(1, int(target_sh * 0.33 / 100))
                            first_sh = first_lots * 100
                            if first_sh >= 100:
                                pending.append({
                                    "type": "BUY_LONG", "code": s["code"],
                                    "shares": first_sh, "price": s["close"],
                                    "reason": f"试探仓 BS={s['bottom_score']} 排名{s['rank']}",
                                    "cost": first_sh * s["close"] * (1 + TRANSACTION_COST)
                                })

                # 中仓候选（仅牛/震强）
                if quadrant in [MarketQuadrant.BULL, MarketQuadrant.STRONG_SHAKE]:
                    mid_candidates = [s for s in scores[:5]
                                    if s.get("close", 0) > s.get("ma60", 0)
                                    and s.get("vol_ratio", 1.0) > 1.0]
                    for s in mid_candidates[:1]:
                        lot_price = s["close"] * 100
                        if lot_price <= 1000:
                            # v4.2: 单笔¥3,000(3份)
                            target_lots = max(1, int(3000 / lot_price))
                            target_sh = target_lots * 100
                            existing = account.positions.get(s["code"], [])
                            has_mid = any(p.framework == Framework.MID for p in existing)
                            if not has_mid and target_sh >= 100:
                                pending.append({
                                    "type": "BUY_MID", "code": s["code"],
                                    "shares": target_sh, "price": s["close"],
                                    "reason": f"赚钱力排名{s['rank']} 趋势{s['trend_score']}分",
                                    "cost": target_sh * s["close"] * (1 + TRANSACTION_COST)
                                })

                # 短仓候选（v4.2新增）
                short_candidates = [s for s in scores
                                  if s.get("volatility", 0) > 0.25
                                  and s["close"] * 100 <= 500
                                  and s.get("vol_ratio", 1.0) > 0.8]
                for s in short_candidates[:2]:
                    lot_price = s["close"] * 100
                    short_budget = INITIAL_CAPITAL * QUADRANT_PARAMS[quadrant.value]["short"]
                    target_lots = max(1, min(2, int((short_budget * 0.5) / lot_price)))
                    target_sh = target_lots * 100
                    existing = account.positions.get(s["code"], [])
                    has_short = any(p.framework == Framework.SHORT for p in existing)
                    if not has_short and target_sh >= 100:
                        pending.append({
                            "type": "BUY_SHORT", "code": s["code"],
                            "shares": target_sh, "price": s["close"],
                            "reason": f"网格 波动率{s.get('volatility',0)*100:.0f}%",
                            "cost": target_sh * s["close"] * (1 + TRANSACTION_COST),
                            "grid_low": s["close"] * 0.975, "grid_high": s["close"] * 1.025,
                            "grid_stop": s["close"] * 0.95
                        })

            #  韵衡：风控审查+执行
            if pending:
                verified = verify_committee_trades(
                    pending, account, prices, quadrant, date, all_monthly)
                for vt in verified:
                    execute_verified_trade(vt, account, date, all_monthly)

            #  记录月度快照 
            long_pos = sum(p.shares * prices.get(code, 0)
                          for code, pos_list in account.positions.items()
                          for p in pos_list if p.framework == Framework.LONG)
            mid_pos = sum(p.shares * prices.get(code, 0)
                         for code, pos_list in account.positions.items()
                         for p in pos_list if p.framework == Framework.MID)

            all_monthly.append({
                "date": date, "month": month_key,
                "quadrant": quadrant.value, "equity": equity,
                "cash": account.cash, "long_value": long_pos,
                "mid_value": mid_pos, "n_available": len(available),
                "n_scored": len(scores), "n_pending": len(pending),
                "n_verified": len(verified) if pending else 0,
                "top3": [(s["code"], s["name"], s["total_score"])
                         for s in scores[:3]],
            })

    # 年度统计
    year_end_equity = all_daily_eq[-1][1] if all_daily_eq else year_start_equity
    year_return = (year_end_equity - year_start_equity) / year_start_equity if year_start_equity > 0 else 0

    # 年化波动率
    year_returns = []
    for i in range(1, len(all_daily_eq)):
        r = (all_daily_eq[i][1] - all_daily_eq[i-1][1]) / all_daily_eq[i-1][1]
        year_returns.append(r)
    year_vol = (sum((r - sum(year_returns)/len(year_returns))**2
                    for r in year_returns) / len(year_returns)) ** 0.5 * math.sqrt(252) if year_returns else 0

    # 基准收益
    bm_data = data["benchmark"]
    bm_year = [(b.date, b.close) for b in bm_data if str(year) in b.date]
    bm_return = 0
    if len(bm_year) >= 2:
        bm_return = (bm_year[-1][1] - bm_year[0][1]) / bm_year[0][1]

    # 年度交易数
    year_trades = [t for t in account.trades if t["date"][:4] == str(year)]

    result = {
        "year": year,
        "return": year_return,
        "volatility": year_vol,
        "sharpe": year_return / year_vol if year_vol > 0 else 0,
        "benchmark_return": bm_return,
        "alpha": year_return - bm_return,
        "start_equity": year_start_equity or INITIAL_CAPITAL,
        "end_equity": year_end_equity,
        "n_trades": len(year_trades),
        # 传递状态到明年
        "account": account,
        "peak_equity": peak_equity,
        "melt_level": melt_level,
        "melt_cooling": melt_cooling,
        "melt_since": melt_since,
        "all_trades": all_trades + year_trades,
        "all_monthly": all_monthly,
        "all_daily_eq": all_daily_eq,
    }

    # 保存年末状态
    save_year_state(year, account, peak_equity, data_dir)

    # 释放数据（显式清理，帮助GC）
    del data
    import gc
    gc.collect()

    return result


def run_all_years(data_dir: str, years: List[int]) -> Dict:
    """逐年执行回测"""
    print("\n" + "=" * 70)
    print("  Promise v4.0 回测 · 逐年执行")
    print(f"  年份: {years[0]} → {years[-1]}")
    print(f"  初始资金: {INITIAL_CAPITAL:,} yuan")
    print(f"  4GB内存模式: 每年独立加载，峰值~15MB")
    print("=" * 70)

    all_results = {}
    prev = None

    for year in years:
        print(f"\n{''*50}")
        print(f"   {year}年")
        print(f"{''*50}")

        result = run_year(year, data_dir, prev)
        if result:
            all_results[str(year)] = result
            prev = result

            print(f"  收益率: {result['return']*100:+.1f}%  "
                  f"基准: {result['benchmark_return']*100:+.1f}%  "
                  f"超额: {result['alpha']*100:+.1f}%  "
                  f"波动: {result['volatility']*100:.1f}%  "
                  f"交易: {result['n_trades']}笔  "
                  f"期末: {result['end_equity']:,.0f}")

    # ============================================================
    # 汇总报告
    # ============================================================
    print("\n" + "=" * 70)
    print("   全周期汇总")
    print("=" * 70)

    annual_list = []
    for yr, r in all_results.items():
        annual_list.append({
            "year": yr, "return": r["return"], "volatility": r["volatility"],
            "sharpe": r["sharpe"], "benchmark_return": r["benchmark_return"],
            "alpha": r["alpha"], "end_equity": r["end_equity"],
            "n_trades": r["n_trades"],
        })

    print(f"\n  {'年份':<6} {'收益率':>8} {'波动率':>8} {'夏普':>6} {'沪深300':>8} {'超额':>8} {'交易':>5} {'期末':>10}")
    print("  " + "-" * 75)
    for a in annual_list:
        print(f"  {a['year']:<6} {a['return']*100:>7.1f}% {a['volatility']*100:>7.1f}% "
              f"{a['sharpe']:>5.2f} {a['benchmark_return']*100:>7.1f}% "
              f"{a['alpha']*100:>7.1f}% {a['n_trades']:>5} {a['end_equity']:>9,.0f}")

    # 全周期
    if prev:
        final_eq = prev["end_equity"]
        total_ret = (final_eq - INITIAL_CAPITAL) / INITIAL_CAPITAL

        all_daily = prev.get("all_daily_eq", [])
        # 最大回撤
        max_dd = 0
        peak = INITIAL_CAPITAL
        for _, eq in all_daily:
            peak = max(peak, eq)
            dd = (eq - peak) / peak
            max_dd = min(max_dd, dd)

        # 全周期波动率
        all_rets = []
        for i in range(1, len(all_daily)):
            r = (all_daily[i][1] - all_daily[i-1][1]) / all_daily[i-1][1]
            all_rets.append(r)
        total_vol = (sum((r - sum(all_rets)/len(all_rets))**2
                        for r in all_rets) / len(all_rets)) ** 0.5 * math.sqrt(252) if all_rets else 0

        # 基准全程
        bm_total_ret = 1.0
        for a in annual_list:
            bm_total_ret *= (1 + a["benchmark_return"])
        bm_total_ret -= 1

        # 总交易
        total_trades = sum(a["n_trades"] for a in annual_list)

        # 滚动6年检查
        rolling_6y_ok = True
        for year in range(2019, 2025):
            cum = 1.0
            for y in range(year, min(year + 6, 2027)):
                r = all_results.get(str(y), {}).get("return", 0)
                cum *= (1 + r)
            six_year_ret = cum - 1
            status = "" if six_year_ret > 0 else ""
            if six_year_ret <= 0:
                rolling_6y_ok = False
            print(f"\n  滚动6年 {year}-{year+5}: {six_year_ret*100:+.1f}% {status}")

        print(f"\n   全周期")
        print(f"  累计收益:    {total_ret*100:+.1f}%")
        print(f"  年化波动率:  {total_vol*100:.1f}%")
        print(f"  最大回撤:    {max_dd*100:.1f}%")
        print(f"  沪深300:     {bm_total_ret*100:+.1f}%")
        print(f"  超额收益:    {(total_ret - bm_total_ret)*100:+.1f}%")
        print(f"  总交易次数:  {total_trades}")
        print(f"  期末权益:    {final_eq:,.0f}")
        print(f"  6年必赚:     {' 通过' if rolling_6y_ok else ' 未通过'}")

        # 池子变化（每月快照样本）
        if prev.get("all_monthly"):
            print(f"\n   精选池月度变化 (采样)")
            for snap in prev["all_monthly"][::6]:  # 每6个月采样
                top3 = ", ".join(f"{s[1]}({s[2]}分)" for s in snap.get("top3", []))
                print(f"  {snap['month']} | {snap['quadrant']:<4} | "
                      f"可用{snap['n_available']}只 | 评分{snap['n_scored']}只 | "
                      f"长仓{snap['long_value']:,.0f} 中仓{snap['mid_value']:,.0f} | {top3}")

    return {"annual": annual_list, "total_ret": total_ret, "max_dd": max_dd,
            "final_eq": final_eq if prev else INITIAL_CAPITAL}


# ============================================================
# 入口
# ============================================================
if __name__ == "__main__":
    import sys
    import gc

    DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "回测数据", "v4.0")

    if "--help" in sys.argv or "-h" in sys.argv:
        print("""
Promise v4.0 回测引擎 · 低内存版
================================
用法:
  python3 回测引擎_v4.0.py --year=2019    运行单年
  python3 回测引擎_v4.0.py --all           运行全部7年(2019-2026)
  python3 回测引擎_v4.0.py --years=2019,2020  运行指定年份

数据要求:
  回测数据/v4.0/year_2019.json  (每年一个JSON文件)
  回测数据/v4.0/state_2019.json  (每年年末状态，自动生成)

4GB内存约束:
  峰值内存 ~15MB（单年数据+引擎）
  每年跑完自动释放内存，加载下一年
        """)
        sys.exit(0)

    # 确定运行年份
    years_to_run = []
    for arg in sys.argv:
        if arg == "--all":
            years_to_run = list(range(2019, 2027))
            break
        elif arg.startswith("--year="):
            years_to_run = [int(arg.split("=")[1])]
        elif arg.startswith("--years="):
            years_to_run = [int(y) for y in arg.split("=")[1].split(",")]

    if not years_to_run:
        # 默认：检查哪些年份数据已就绪
        years_to_run = []
        for y in range(2019, 2027):
            if os.path.exists(os.path.join(DATA_DIR, f"year_{y}.json")):
                years_to_run.append(y)
        if not years_to_run:
            print(" 未找到数据文件。请先运行数据获取脚本。")
            print(f"   数据目录: {DATA_DIR}")
            sys.exit(1)
        print(f" 找到 {len(years_to_run)} 年数据: {years_to_run[0]}-{years_to_run[-1]}")

    run_all_years(DATA_DIR, years_to_run)
