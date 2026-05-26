#!/usr/bin/env python3
"""
QDII ETF 日线K线数据拉取脚本
用途：v4.1研究端即刻行动-任务1
日期：2026-05-23
作者：锦言（研究总监）

拉取7只QDII ETF日线（2019.1.1至今，前复权），保存为JSON

需要在MCP可用的Claude Code会话中逐只调用 get_history_kline
本脚本为框架文档，实际操作见下方MCP调用说明
"""

import json
import os

# ============================================================
# 配置
# ============================================================
DATA_DIR = "D:/project/A股投资/回测数据/v4.0/raw"
START_DATE = "2019-01-01"
END_DATE = "2026-05-22"

# QDII ETF列表（T1港股 + T2美股）
QDII_ETF_LIST = [
    # T1 港股QDII（立即开放）
    ("sh513180", "恒生科技ETF华夏", "HSTECH", "港股", "T1"),
    ("sz159920", "恒生ETF华夏", "HSI", "港股", "T1"),
    ("sh510900", "H股ETF易方达", "HSCEI", "港股", "T1"),
    # T2 美股QDII（观察期）
    ("sh513100", "纳指ETF国泰", "NDX", "美股", "T2"),
    ("sz159941", "纳指ETF广发", "NDX", "美股", "T2"),
    ("sh513500", "标普500ETF博时", "SPX", "美股", "T2"),
    ("sz159612", "标普500ETF南方", "SPX", "美股", "T2"),
]


def main():
    print("=" * 70)
    print("  QDII ETF 日线K线数据拉取")
    print(f"  日期范围: {START_DATE} → {END_DATE}")
    print(f"  ETF总数: {len(QDII_ETF_LIST)}")
    print("=" * 70)
    print()

    os.makedirs(DATA_DIR, exist_ok=True)

    for code, name, index_code, region, tier in QDII_ETF_LIST:
        filepath = os.path.join(DATA_DIR, f"etf_{code}_daily.json")

        if os.path.exists(filepath):
            print(f"  [SKIP] {code} {name} — 文件已存在: {filepath}")
            continue

        print(f"  [TODO] {code} {name} ({region} {tier})")
        print(f"         → 需在MCP会话中调用:")
        print(f'           get_history_kline(')
        print(f'             symbol="{code}",')
        print(f'             period="daily",')
        print(f'             adjust="qfq",')
        print(f'             startDate="{START_DATE}",')
        print(f'             endDate="{END_DATE}"')
        print(f'           )')
        print(f'         → 保存为: {filepath}')
        print()

    print("=" * 70)
    print("  提示：以上MCP调用需在Claude Code会话中逐只执行。")
    print("  每只拉取后保存为: 回测数据/v4.0/raw/etf_{code}_daily.json")
    print("=" * 70)


if __name__ == "__main__":
    main()
