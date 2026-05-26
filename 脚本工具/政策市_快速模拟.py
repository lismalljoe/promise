#!/usr/bin/env python3
"""
政策市快速模拟 v0.1
===================
基于锦言的政策主线历史映射，按政策信号切换ETF持仓
"知道答案"版本——直接使用事后确认的政策主线
目的：看看如果完美执行政策市框架，能赚多少

运行：python 政策市_快速模拟.py
"""

import json
import os
import sys
from datetime import datetime

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "回测数据", "v4.0")
INITIAL = 20_000
COST = 0.0003

# ============================================================
# 政策主线时间表（来源：锦言 政策主线历史映射 2019-2026）
# 格式：(起始日, 结束日, 主线名称, [(ETF代码, 仓位比例), ...])
# ============================================================
POLICY_SCHEDULE = [
    # ================================================================
    # 2005-2018：ETF工具匮乏期，用有限工具尽可能映射政策方向
    # ================================================================

    # === 2005 === 股改启动+汇改，熊市末期→牛市起点
    ("2005-01-04", "2005-06-30", "熊市末期-防御", [
        ("CASH", 0.60),
        ("510050", 0.40),   # 上证50(价值锚)
    ]),
    ("2005-07-01", "2005-12-30", "股改+汇改启动", [
        ("510050", 0.80),   # 上证50(金融+地产权重高)
        ("CASH", 0.20),
    ]),

    # === 2006 === 股改全面铺开+融资融券+经济过热
    ("2006-01-04", "2006-12-29", "股改牛市", [
        ("510050", 0.90),   # 上证50(券商+银行+资源)
        ("CASH", 0.10),
    ]),

    # === 2007 === 超级牛市冲顶+530半夜鸡叫+6124见顶
    ("2007-01-04", "2007-10-16", "超级牛市-资源+金融", [
        ("510050", 0.90),   # 上证50(资源+金融+地产)
        ("CASH", 0.10),
    ]),
    ("2007-10-17", "2007-12-28", "6124见顶-防御", [
        ("CASH", 0.60),
        ("510050", 0.40),
    ]),

    # === 2008 === 全球金融危机
    ("2008-01-02", "2008-11-07", "金融危机-现金为王", [
        ("CASH", 0.80),
        ("510050", 0.20),
    ]),
    ("2008-11-10", "2008-12-31", "4万亿出台-全力做多", [
        ("510050", 0.80),   # 基建+水泥+银行
        ("CASH", 0.20),
    ]),

    # === 2009 === 4万亿大反弹+十大产业振兴
    ("2009-01-05", "2009-07-31", "4万亿主升浪", [
        ("510050", 0.80),   # 基建+地产+银行+资源
        ("CASH", 0.20),
    ]),
    ("2009-08-03", "2009-12-31", "反弹见顶-震荡", [
        ("510050", 0.50),
        ("510880", 0.30),   # 红利防守
        ("CASH", 0.20),
    ]),

    # === 2010 === 调结构+地产调控+七大战略新兴产业
    ("2010-01-04", "2010-06-30", "调控震荡-防御", [
        ("510880", 0.40),
        ("510050", 0.30),
        ("CASH", 0.30),
    ]),
    ("2010-07-01", "2010-11-11", "稀土+资源脉冲", [
        ("510050", 0.70),   # 有色+资源权重
        ("CASH", 0.30),
    ]),
    ("2010-11-12", "2010-12-31", "政策收紧-防御", [
        ("CASH", 0.60),
        ("510880", 0.40),
    ]),

    # === 2011-2012 === 慢熊+钱荒
    ("2011-01-04", "2012-01-06", "慢熊-防御", [
        ("CASH", 0.50),
        ("510880", 0.50),
    ]),
    ("2012-01-09", "2012-11-30", "降息周期+创业板触底", [
        ("510050", 0.30),
        ("159915", 0.30),   # 创业板ETF(2011.12成立)
        ("510880", 0.20),
        ("CASH", 0.20),
    ]),
    ("2012-12-03", "2012-12-31", "年底银行股暴动", [
        ("510050", 0.80),
        ("CASH", 0.20),
    ]),

    # === 2013 === 创业板独立牛市+主板震荡
    ("2013-01-04", "2013-12-31", "创业板牛-传媒游戏互联网+", [
        ("159915", 0.55),   # 创业板ETF(传媒/游戏/TMT)
        ("510050", 0.25),
        ("CASH", 0.20),
    ]),

    # === 2014 === 上半年震荡+下半年券商暴动（杠杆牛启动）
    ("2014-01-02", "2014-07-22", "牛市前夜-震荡", [
        ("159915", 0.30),
        ("510050", 0.30),
        ("CASH", 0.40),
    ]),
    ("2014-07-23", "2014-12-31", "降息+券商暴动+一带一路", [
        ("510050", 0.55),   # 券商+银行+基建
        ("159915", 0.25),
        ("CASH", 0.20),
    ]),

    # === 2015 === 杠杆牛冲顶+股灾
    ("2015-01-05", "2015-06-12", "杠杆牛-互联网+一带一路", [
        ("159915", 0.40),   # 创业板/互联网+
        ("510050", 0.35),   # 一带一路+国企改革
        ("CASH", 0.25),
    ]),
    ("2015-06-15", "2015-08-26", "股灾1.0-现金为王", [
        ("CASH", 1.00),
    ]),
    ("2015-08-27", "2015-12-23", "救市反弹+四季度行情", [
        ("510050", 0.40),
        ("159915", 0.30),
        ("CASH", 0.30),
    ]),
    ("2015-12-24", "2015-12-31", "熔断前夜-减仓", [
        ("CASH", 0.70),
        ("510880", 0.30),
    ]),

    # === 2016 === 熔断+供给侧改革+白马崛起
    ("2016-01-04", "2016-01-28", "熔断暴跌-现金", [
        ("CASH", 1.00),
    ]),
    ("2016-01-29", "2016-12-30", "供给侧改革+白马修复", [
        ("510050", 0.45),   # 白酒+银行+资源
        ("510880", 0.30),   # 红利(供给侧受益)
        ("CASH", 0.25),
    ]),

    # === 2017 === 漂亮50+价值牛+MSCI纳入
    ("2017-01-03", "2017-12-29", "漂亮50-价值牛", [
        ("510050", 0.55),   # 平安+茅台+美的+招行+恒瑞
        ("510880", 0.25),
        ("CASH", 0.20),
    ]),

    # === 2018 === 去杠杆+贸易战→全年熊市
    ("2018-01-02", "2018-10-18", "贸易战熊市-防御", [
        ("CASH", 0.65),
        ("510880", 0.35),
    ]),
    ("2018-10-19", "2018-12-28", "政策底-民企座谈会+降准", [
        ("510050", 0.40),
        ("510880", 0.30),
        ("CASH", 0.30),
    ]),

    # ================================================================
    # 2019-2026：ETF工具完备期，精确映射政策主线
    # ================================================================
    # 2019.01-04: 春季行情，券商+消费领涨
    ("2019-01-02", "2019-04-30", "春季宽松", [
        ("512880", 0.35),   # 证券ETF
        ("512690", 0.35),   # 酒ETF
        ("159915", 0.30),   # 创业板ETF
    ]),
    # 2019.05-06: 贸易战升级+回调，防御
    ("2019-05-01", "2019-06-30", "贸易战回调-防御", [
        ("512800", 0.40),   # 银行ETF
        ("510880", 0.40),   # 红利ETF
        ("CASH", 0.20),   # 银华日利(现金替代)
    ]),
    # 2019.07-12: 科创板开板+半导体国产替代+5G
    ("2019-07-01", "2019-12-31", "科创+半导体", [
        ("512480", 0.30),   # 半导体ETF (2019.05成立)
        ("159915", 0.25),   # 创业板ETF
        ("512690", 0.25),   # 酒ETF
        ("512880", 0.20),   # 证券ETF
    ]),

    # === 2020 ===
    # 2020.01-03: 疫情崩盘，现金+防御
    ("2020-01-02", "2020-03-31", "疫情防御", [
        ("CASH", 0.40),   # 现金
        ("512010", 0.30),   # 医药ETF
        ("510880", 0.30),   # 红利ETF
    ]),
    # 2020.04-09: V型反弹+全球放水，新基建+新能源+消费+医药
    ("2020-04-01", "2020-09-30", "疫后复苏", [
        ("515030", 0.25),   # 新能源车ETF (2020.03成立)
        ("512480", 0.20),   # 半导体ETF
        ("512010", 0.20),   # 医药ETF
        ("512690", 0.20),   # 酒ETF
        ("159915", 0.15),   # 创业板ETF
    ]),
    # 2020.10-12: 双碳首提(9月)+新能源加速
    ("2020-10-01", "2020-12-31", "双碳启动", [
        ("515030", 0.35),   # 新能源车ETF
        ("512690", 0.25),   # 酒ETF
        ("159915", 0.20),   # 创业板ETF
        ("512480", 0.20),   # 半导体ETF
    ]),

    # === 2021 ===
    # 2021.01-02: 核心资产最后疯狂
    ("2021-01-01", "2021-02-28", "核心资产冲顶", [
        ("512690", 0.35),   # 酒ETF
        ("159915", 0.25),   # 创业板
        ("515030", 0.25),   # 新能源车
        ("512010", 0.15),   # 医药
    ]),
    # 2021.03-09: 双碳深化，新能源独牛
    ("2021-03-01", "2021-09-30", "双碳深化-新能源独牛", [
        ("515030", 0.35),   # 新能源车ETF
        ("515790", 0.25),   # 光伏ETF (2021.06成立，前用新能源车)
        ("510500", 0.20),   # 中证500(专精特新)
        ("512480", 0.20),   # 半导体
    ]),
    # 2021.10-12: 专精特新+北交所+纠偏
    ("2021-10-01", "2021-12-31", "专精特新", [
        ("510500", 0.30),   # 中证500
        ("512100", 0.25),   # 中证1000
        ("515030", 0.25),   # 新能源车(仍强)
        ("CASH", 0.20),   # 现金
    ]),

    # === 2022 ===
    # 2022.01-04: 三重冲击，防御为主
    ("2022-01-01", "2022-04-30", "三重冲击防御", [
        ("CASH", 0.35),   # 现金
        ("512800", 0.35),   # 银行ETF
        ("510880", 0.30),   # 红利ETF
    ]),
    # 2022.05-10: 稳增长+超跌反弹+二次探底
    ("2022-05-01", "2022-10-31", "稳增长震荡", [
        ("515030", 0.25),   # 新能源车(汽车刺激)
        ("512800", 0.25),   # 银行
        ("510880", 0.25),   # 红利
        ("CASH", 0.25),   # 现金
    ]),
    # 2022.11-12: 放开+三支箭+中特估→强力反弹
    ("2022-11-01", "2022-12-31", "放开反弹", [
        ("512690", 0.30),   # 酒ETF
        ("512200", 0.20),   # 房地产ETF
        ("510050", 0.20),   # 上证50(中特估)
        ("512010", 0.15),   # 医药
        ("512800", 0.15),   # 银行
    ]),

    # === 2023 ===
    # 2023.01-04: AI/ChatGPT爆发+中特估
    ("2023-01-01", "2023-04-30", "AI爆发+中特估", [
        ("159819", 0.25),   # AI ETF
        ("159869", 0.20),   # 游戏ETF(AI+)
        ("510050", 0.20),   # 上证50(中特估)
        ("515400", 0.20),   # 大数据ETF
        ("512480", 0.15),   # 半导体
    ]),
    # 2023.05-07: 回调+活跃资本市场预期
    ("2023-05-01", "2023-07-31", "期待政策", [
        ("510880", 0.30),   # 红利(防御)
        ("159819", 0.25),   # AI
        ("512880", 0.25),   # 券商(活跃资本市场预期)
        ("CASH", 0.20),   # 现金
    ]),
    # 2023.08-12: 降印花税高开低走+化债+磨底
    ("2023-08-01", "2023-12-31", "政策托底但磨底", [
        ("510880", 0.30),   # 红利
        ("512800", 0.25),   # 银行
        ("515400", 0.20),   # 大数据/信创
        ("159819", 0.15),   # AI(底仓)
        ("CASH", 0.10),   # 现金
    ]),

    # === 2024 ===
    # 2024.01-04: 新质生产力+央企市值管理+新国九条
    ("2024-01-01", "2024-04-30", "新质生产力+中特估", [
        ("512800", 0.25),   # 银行(高股息+中特估)
        ("510880", 0.25),   # 红利
        ("512480", 0.20),   # 半导体(大基金三期预期)
        ("159819", 0.15),   # AI
        ("CASH", 0.15),   # 现金
    ]),
    # 2024.05-09: 阴跌期，极度防御
    ("2024-05-01", "2024-09-23", "阴跌防御", [
        ("CASH", 0.35),   # 现金
        ("512800", 0.35),   # 银行
        ("510880", 0.30),   # 红利
    ]),
    # 2024.09-12: 924政策牛爆发!
    ("2024-09-24", "2024-12-31", "924政策牛", [
        ("512880", 0.25),   # 券商ETF
        ("512480", 0.25),   # 半导体
        ("588000", 0.20),   # 科创50
        ("159819", 0.15),   # AI
        ("513180", 0.15),   # 恒生科技
    ]),

    # === 2025 ===
    # 2025.01-04: AI全产业链+机器人+DeepSeek
    ("2025-01-01", "2025-04-30", "AI+机器人春季行情", [
        ("159819", 0.30),   # AI ETF
        ("562500", 0.25),   # 机器人ETF
        ("588200", 0.20),   # 科创芯片
        ("588000", 0.15),   # 科创50
        ("CASH", 0.10),   # 现金
    ]),
    # 2025.05-08: 震荡分化
    ("2025-05-01", "2025-08-31", "AI分化震荡", [
        ("159819", 0.25),   # AI
        ("562500", 0.20),   # 机器人
        ("512800", 0.20),   # 银行(防御)
        ("510880", 0.20),   # 红利(防御)
        ("CASH", 0.15),   # 现金
    ]),
    # 2025.09-今: 待定，先延用
    ("2025-09-01", "2026-05-22", "等待方向", [
        ("510880", 0.30),   # 红利
        ("159819", 0.25),   # AI底仓
        ("512800", 0.25),   # 银行
        ("CASH", 0.20),   # 现金
    ]),
]


def load_all_data():
    """加载所有年份数据"""
    all_prices = {}  # {code: {date: close}}
    all_benchmark = {}  # {date: close}

    for year in range(2005, 2027):
        fpath = os.path.join(DATA_DIR, f"year_{year}.json")
        if not os.path.exists(fpath):
            continue
        with open(fpath, 'r', encoding='utf-8') as f:
            data = json.load(f)

        for code, bars in data.get("etfs", {}).items():
            if code not in all_prices:
                all_prices[code] = {}
            for b in bars:
                all_prices[code][b["date"]] = b["close"]

        for b in data.get("benchmark", []):
            all_benchmark[b["date"]] = b["close"]

    return all_prices, all_benchmark


def get_price(code, date, all_prices):
    """获取某ETF在某日期的价格，如不存在则返回最近的"""
    if code not in all_prices:
        # 尝试用银华日利替代（现金等价物，价格恒为100）
        if code == "CASH":
            return 100.0
        return None

    prices = all_prices[code]
    if date in prices:
        return prices[date]

    # 找最近的前一个交易日
    dates = sorted(prices.keys())
    prev = None
    for d in dates:
        if d > date:
            break
        prev = d
    return prices.get(prev) if prev else None


def simulate(all_prices, all_benchmark):
    """执行政策市模拟"""
    cash = INITIAL
    holdings = {}  # {code: shares}
    total_value_history = []
    trades_log = []
    current_period = None

    all_dates = sorted(set(
        d for prices in all_prices.values()
        for d in prices.keys()
    ))

    for period in POLICY_SCHEDULE:
        start_date, end_date, name, allocation = period

        # 找到该时段内的所有交易日
        period_dates = [d for d in all_dates if start_date <= d <= end_date]
        if not period_dates:
            continue

        # 在时段开始时调仓
        trade_date = period_dates[0]
        if current_period == name:
            continue
        current_period = name

        # 计算当前总资产
        total_value = cash
        for code, shares in holdings.items():
            price = get_price(code, trade_date, all_prices)
            if price:
                total_value += shares * price
        if total_value <= 0:
            continue

        # 清仓现有持仓
        for code, shares in list(holdings.items()):
            price = get_price(code, trade_date, all_prices)
            if price and shares > 0:
                cash += shares * price * (1 - COST)
                trades_log.append((trade_date, "SELL", code, shares, price))
        holdings.clear()

        # 按新分配买入
        for code, weight in allocation:
            if code == "CASH":
                # 现金等价物，不真的买
                cash += total_value * weight
                continue

            price = get_price(code, trade_date, all_prices)
            if price is None or price <= 0:
                # ETF尚未成立，资金留在现金
                cash += total_value * weight
                continue

            target_value = total_value * weight
            shares = int(target_value / price / 100) * 100
            if shares >= 100:
                cost = shares * price * (1 + COST)
                if cost <= cash:
                    cash -= cost
                    holdings[code] = holdings.get(code, 0) + shares
                    trades_log.append((trade_date, "BUY", code, shares, price))
                else:
                    cash += target_value  # 钱不够，留现金
            else:
                cash += target_value  # 不够1手，留现金

        print(f"  {trade_date} | {name:<20} | 调仓 | 净值 {_calc_nav(trade_date, all_prices):,.0f}")

    # 计算每日净值曲线
    daily_curve = []
    for date in sorted(all_dates):
        if date < POLICY_SCHEDULE[0][0]:
            continue
        nav = _calc_nav(date, all_prices)
        bm = all_benchmark.get(date)
        daily_curve.append((date, nav, bm))

    return daily_curve, trades_log


def _calc_nav(date, all_prices):
    """计算当日净值（需要全局状态）"""
    # 简化：从trades重建市值
    # 实际上需要逐日跟踪持仓，这里我们简化为用价格直接算
    # 这个方法在simulate里不适用，需要重构...
    return 0  # placeholder


def simulate_v2(all_prices, all_benchmark):
    """
    V2: 逐日模拟，不依赖事后净值计算
    """
    cash = INITIAL
    holdings = {}  # {code: shares}
    current_allocation = None
    trades_log = []

    # 生成完整日期序列
    all_dates = set()
    for prices in all_prices.values():
        all_dates.update(prices.keys())
    all_dates = sorted(all_dates)
    all_dates = [d for d in all_dates if "2005-01-04" <= d <= "2026-05-22"]

    # 建立日期→政策时段的映射
    date_to_period = {}
    for period in POLICY_SCHEDULE:
        start, end, name, alloc = period
        for d in all_dates:
            if start <= d <= end:
                date_to_period[d] = (name, alloc)

    daily_curve = []
    last_trade_date = None

    for date in all_dates:
        period_info = date_to_period.get(date)
        if period_info is None:
            continue

        period_name, target_alloc = period_info

        # 调仓日：新时段开始
        if period_name != current_allocation:
            current_allocation = period_name

            # 计算总资产
            total_value = cash
            for code, shares in holdings.items():
                price = get_price(code, date, all_prices)
                if price:
                    total_value += shares * price

            if total_value > 0:
                # 清仓
                for code, shares in list(holdings.items()):
                    price = get_price(code, date, all_prices)
                    if price and shares > 0:
                        cash += shares * price * (1 - COST)
                        trades_log.append((date, "SELL", code, shares, price, period_name))
                holdings.clear()

                # 重新分配
                new_cash = 0.0
                for code, weight in target_alloc:
                    if code == "CASH":
                        new_cash += total_value * weight
                        continue

                    price = get_price(code, date, all_prices)
                    if price is None or price <= 0:
                        new_cash += total_value * weight
                        continue

                    target_value = total_value * weight
                    shares = int(target_value / price / 100) * 100
                    if shares >= 100:
                        cost = shares * price * (1 + COST)
                        holdings[code] = holdings.get(code, 0) + shares
                        new_cash += target_value - cost
                        trades_log.append((date, "BUY", code, shares, price, period_name))
                    else:
                        new_cash += target_value

                cash = new_cash
                last_trade_date = date

        # 计算当日净值
        total = cash
        for code, shares in holdings.items():
            price = get_price(code, date, all_prices)
            if price:
                total += shares * price

        bm_price = all_benchmark.get(date)
        daily_curve.append((date, total, bm_price, period_name))

    return daily_curve, trades_log


def analyze(daily_curve, trades_log):
    """分析结果"""
    if not daily_curve:
        return

    start_nav = INITIAL
    end_nav = daily_curve[-1][1]
    total_return = (end_nav - start_nav) / start_nav

    # 基准收益
    bm_start = None
    bm_end = None
    for date, nav, bm, _ in daily_curve:
        if bm and bm_start is None:
            bm_start = bm
        if bm:
            bm_end = bm
    bm_return = (bm_end - bm_start) / bm_start if bm_start and bm_end else 0

    # 最大回撤
    peak = INITIAL
    max_dd = 0
    for _, nav, _, _ in daily_curve:
        peak = max(peak, nav)
        dd = (nav - peak) / peak
        max_dd = min(max_dd, dd)

    # 年度统计
    yearly = {}
    for date, nav, bm, _ in daily_curve:
        year = date[:4]
        if year not in yearly:
            yearly[year] = {"start": nav, "end": nav, "bm_start": bm, "bm_end": bm}
        yearly[year]["end"] = nav
        if bm:
            yearly[year]["bm_end"] = bm

    print("\n" + "=" * 70)
    print("  政策市快速模拟 · 结果")
    print("=" * 70)

    print(f"\n  {'年份':<6} {'政策模拟':>8} {'沪深300':>8} {'超额':>8}")
    print("  " + "-" * 40)
    for year in sorted(yearly):
        y = yearly[year]
        r = (y["end"] - y["start"]) / y["start"] if y["start"] > 0 else 0
        bmr = (y["bm_end"] - y.get("bm_start", y["bm_end"])) / y.get("bm_start", 1) if y.get("bm_start") else 0
        print(f"  {year:<6} {r*100:>7.1f}% {bmr*100:>7.1f}% {(r-bmr)*100:>7.1f}%")

    print(f"\n  全周期")
    print(f"  累计收益:    {total_return*100:+.1f}%")
    print(f"  基准收益:    {bm_return*100:+.1f}%")
    print(f"  超额收益:    {(total_return - bm_return)*100:+.1f}%")
    print(f"  最大回撤:    {max_dd*100:.1f}%")
    print(f"  期末净值:    {end_nav:,.0f}")
    print(f"  调仓次数:    {len([t for t in trades_log if t[1]=='BUY'])}")

    # 各时段表现
    print(f"\n  各政策时段表现")
    print(f"  {'时段':<25} {'调仓日':<12} {'操作':<6} {'标的':<12} {'价格':>7}")
    print("  " + "-" * 65)
    for t in trades_log:
        date, action, code, shares, price, name = t
        print(f"  {name:<25} {date:<12} {action:<6} {code:<12} {price:>7.3f}")

    return total_return, bm_return, max_dd, end_nav


def main():
    print("  加载数据...")
    all_prices, all_benchmark = load_all_data()
    print(f"  已加载 {len(all_prices)} 只ETF, {len(all_benchmark)} 天基准数据")

    print("\n  执行政策市模拟...")
    daily_curve, trades_log = simulate_v2(all_prices, all_benchmark)
    print(f"  完成。{len(daily_curve)} 个交易日, {len(trades_log)} 笔交易")

    analyze(daily_curve, trades_log)


if __name__ == "__main__":
    main()
