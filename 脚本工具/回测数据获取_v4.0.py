#!/usr/bin/env python3
"""
Promise v4.0 回测数据获取脚本
==============================
在 WSL Ubuntu 中运行，通过 MCP 拉取所有 ETF 的历史日线数据。

使用方法：
  cd /mnt/c/Users/Administrator/Desktop/A股投资/脚本工具
  python3 回测数据获取_v4.0.py

或逐个ETF获取：
  python3 回测数据获取_v4.0.py --etf sh510300

输出：回测数据/v4.0/{ETF代码}.json
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta

# ============================================================
# 配置
# ============================================================
DATA_DIR = "/mnt/c/Users/Administrator/Desktop/A股投资/回测数据/v4.0"
START_DATE = "2018-01-01"  # 回测从2019开始，但需要2018数据计算MA
END_DATE = "2026-05-22"

# ETF列表（按上市时间排序）
ETF_LIST = [
    # (代码, 名称, 上市日期, 最早可获取数据的日期)
    ("sh510050", "上证50ETF", "2005-02-23", "2018-01-01"),
    ("sh510300", "沪深300ETF", "2012-05-28", "2018-01-01"),
    ("sh510500", "中证500ETF", "2013-03-15", "2018-01-01"),
    ("sz159915", "创业板ETF", "2011-12-09", "2018-01-01"),
    ("sz159919", "沪深300ETF嘉实", "2012-05-07", "2018-01-01"),
    ("sh510880", "红利ETF", "2006-09-26", "2018-01-01"),
    ("sh512010", "医药ETF", "2014-06-26", "2018-01-01"),
    ("sh512660", "军工ETF", "2016-08-08", "2018-01-01"),
    ("sh512690", "酒ETF", "2015-10-19", "2018-01-01"),
    ("sh512800", "银行ETF", "2017-09-18", "2018-01-01"),
    ("sh512880", "证券ETF", "2016-09-27", "2018-01-01"),
    ("sh513100", "纳指ETF", "2015-05-25", "2018-01-01"),
    ("sh513050", "中概互联ETF", "2017-02-23", "2018-01-01"),
    ("sh518880", "黄金ETF", "2013-07-29", "2018-01-01"),
    ("sh512100", "中证1000ETF", "2018-09-21", "2019-09-21"),
    ("sh515050", "5G通信ETF", "2020-02-20", "2021-02-20"),
    ("sz159819", "人工智能ETF", "2020-02-20", "2021-02-20"),
    ("sh515030", "新能源车ETF", "2020-03-11", "2021-03-11"),
    ("sz159996", "家电ETF", "2020-02-27", "2021-02-27"),
    ("sh588000", "科创50ETF", "2020-11-16", "2021-11-16"),
    ("sh515790", "光伏ETF", "2021-06-18", "2022-06-18"),
    ("sh516880", "芯片ETF", "2021-03-09", "2022-03-09"),
    ("sz159865", "养殖ETF", "2021-03-08", "2022-03-08"),
    ("sh513180", "恒生科技ETF", "2021-06-18", "2022-06-18"),
    ("sh588050", "科创50易方达", "2021-11-01", "2022-11-01"),
    ("sz159869", "游戏ETF", "2021-02-25", "2022-02-25"),
    ("sh588200", "科创芯片ETF", "2022-04-27", "2023-04-27"),
    ("sh562500", "机器人ETF", "2022-08-18", "2023-08-18"),
]

# 基准数据
BENCHMARK = ("sh000300", "沪深300指数")

# 指数PE数据（用于估值维度）
INDEX_LIST = [
    "sh000016",  # 上证50
    "sh000300",  # 沪深300
    "sz399006",  # 创业板指
    "sh000688",  # 科创50
    "sh000905",  # 中证500
    "sh000852",  # 中证1000
]


def fetch_kline_data(etf_code: str, start: str, end: str) -> list:
    """
    调用MCP获取K线数据（含MA指标）
    注意：此函数需要在MCP可用环境中运行
    实际运行时需通过MCP客户端调用
    """
    # 这是MCP调用的占位符
    # 实际数据通过 mcp__stock-sdk__get_kline_with_indicators 获取
    # 参数：symbol=etf_code, period="daily", adjust="qfq",
    #       startDate=start, endDate=end,
    #       indicators={"ma":{"periods":[20,60,120,250]}}
    pass


def fetch_index_pe(index_code: str, date: str) -> float:
    """获取指数PE（占位符，实际通过MCP获取）"""
    pass


def save_etf_data(etf_code: str, data: list):
    """将ETF数据保存为JSON"""
    filepath = os.path.join(DATA_DIR, f"{etf_code}.json")
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump({
            "code": etf_code,
            "data": data
        }, f, ensure_ascii=False, indent=2)
    print(f"  ✅ 保存 {etf_code}.json ({len(data)} 条)")


def main():
    print("=" * 60)
    print("  Promise v4.0 回测数据获取")
    print(f"  数据目录: {DATA_DIR}")
    print(f"  日期范围: {START_DATE} → {END_DATE}")
    print(f"  ETF总数: {len(ETF_LIST)}")
    print("=" * 60)

    os.makedirs(DATA_DIR, exist_ok=True)

    # 检查命令行参数
    target_etf = None
    if len(sys.argv) > 1:
        for arg in sys.argv:
            if arg.startswith("--etf="):
                target_etf = arg.split("=")[1]

    for etf_code, etf_name, listing_date, data_start in ETF_LIST:
        if target_etf and etf_code != target_etf:
            continue

        # 检查是否已下载
        filepath = os.path.join(DATA_DIR, f"{etf_code}.json")
        if os.path.exists(filepath):
            print(f"  ⏭️  {etf_code} {etf_name} 已存在，跳过")
            continue

        print(f"  📥 获取 {etf_code} {etf_name} ...")

        # 实际运行时取消注释：
        # data = fetch_kline_data(etf_code, max(data_start, START_DATE), END_DATE)
        # if data:
        #     save_etf_data(etf_code, data)

        time.sleep(0.5)  # API频率控制

    print(f"\n  完成！数据文件在: {DATA_DIR}/")
    print(f"  下一步：python3 回测引擎_v4.0.py --data-dir={DATA_DIR}")


if __name__ == "__main__":
    print("""
    ╔══════════════════════════════════════════════╗
    ║  注意：本脚本为数据获取框架                   ║
    ║  实际数据需通过MCP逐只拉取                     ║
    ║  详见 Claude Code 会话中的执行记录             ║
    ╚══════════════════════════════════════════════╝
    """)
    main()
