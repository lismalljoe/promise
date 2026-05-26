#!/usr/bin/env python3
"""
Promise 每日一键脚本
用法: python3 run_daily.py [--date 2026-05-26] [--quadrant 震强]
"""
import sys, os, json, argparse
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', default=datetime.now().strftime('%Y-%m-%d'))
    parser.add_argument('--quadrant', default='震强', choices=['牛','震强','震弱','熊'])
    parser.add_argument('--positions', default='[]', help='JSON持仓列表')
    args = parser.parse_args()

    positions = json.loads(args.positions) if args.positions else []

    print(f"{'='*50}")
    print(f"  Promise 每日短择扫描")
    print(f"  日期: {args.date} | 象限: {args.quadrant}")
    print(f"  当前持仓: {len(positions)}笔")
    print(f"{'='*50}")

    # 1. 数据拉取（如果今日数据不存在）
    from pull_tushare_data import ensure_today_data
    ensure_today_data(args.date)

    # 2. 市场状态检测
    from market_state import detect_market_state
    quadrant, state8 = detect_market_state(args.date)
    print(f"\n  市场状态: {quadrant} | 8状态码: {state8}")

    # 3. 尾盘摸彩扫描
    from 尾盘摸彩引擎_v1_0 import scan_tail_scalp
    candidates = scan_tail_scalp(args.date, args.quadrant, positions)

    # 4. 输出结果
    print(f"\n  {'='*40}")
    if candidates:
        print(f"  尾盘摸彩候选 ({len(candidates)}个):")
        for i, c in enumerate(candidates):
            print(f"  #{i+1} {c['code']} | {c['lots']}手@{c['entry_price']:.2f} | 止损{c['stop_price']:.2f}")
        print(f"\n  → 明日开盘买入 #{1}，集合竞价观察后执行")
    else:
        print(f"  今日无信号")
    print(f"  {'='*40}")

if __name__ == '__main__':
    main()
