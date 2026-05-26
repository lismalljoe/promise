#!/usr/bin/env python3
"""
run_all_signals.py — Promise v5.0 尾盘摸彩一键信号扫描

用法:
  # 指定日期扫描
  python run_all_signals.py --date 20260526

  # 指定象限
  python run_all_signals.py --date 20260526 --quadrant 震荡偏强

  # 模拟有持仓的场景
  python run_all_signals.py --date 20260526 --positions positions.json

  # 检查最新交易日(自动检测)
  python run_all_signals.py --latest

  # 仅输出到stdout (不保存文件)
  python run_all_signals.py --date 20260526 --print

输出:
  - 信号JSON: D:/PromiseDB/decisions/trade_signals/tail_scalp_signals_{date}.json
  - stdout摘要: 信号个数/评分/手数/风险预算

依赖:
  - A级数据: OHLCV+成交量 (D:/PromiseDB/tushare/daily/daily_YYYY.parquet)
  - 零D级依赖: 不需要PE/PB/行业分类/资金流
"""

import argparse, json, os, sys, time
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from engine.signal_generator import SignalGenerator


def main():
    parser = argparse.ArgumentParser(
        description='Promise v5.0 尾盘摸彩信号扫描 (全A级数据, 零D级依赖)'
    )
    parser.add_argument('--date', type=str, help='目标日期 YYYYMMDD')
    parser.add_argument('--latest', action='store_true', help='自动检测最新交易日')
    parser.add_argument('--quadrant', type=str, default='震荡偏强',
                        choices=['牛市', '震荡偏强', '震荡偏弱', '熊市'])
    parser.add_argument('--mode', type=str, default='tail_scalp',
                        help='模式: tail_scalp/swing_trend/bear_bounce')
    parser.add_argument('--positions', type=str, help='当前持仓JSON文件路径')
    parser.add_argument('--daily-trades', type=int, default=0, help='今日已执行交易数')
    parser.add_argument('--monthly-trades', type=int, default=0, help='本月已执行交易数')
    parser.add_argument('--hot-cold', type=str, default='standard',
                        choices=['standard','hot_1','hot_2','cold_1','cold_2','stop'])
    parser.add_argument('--config', type=str, help='config.json路径(默认脚本工具/config.json)')
    parser.add_argument('--print', action='store_true', help='仅打印不保存')
    parser.add_argument('--verbose', '-v', action='store_true', help='详细输出每只候选详情')
    args = parser.parse_args()

    # 加载配置
    config_path = args.config or str(SCRIPT_DIR / 'config.json')
    if not os.path.exists(config_path):
        print(f"[ERROR] 配置文件不存在: {config_path}")
        sys.exit(1)

    # 初始化引擎
    gen = SignalGenerator(config_path)

    # 确定日期
    if args.latest:
        date_str = _find_latest_date(gen)
        if date_str is None:
            print("[ERROR] 无法自动检测最新交易日")
            sys.exit(1)
        print(f"[INFO] 最新交易日: {date_str}")
    elif args.date:
        date_str = args.date
    else:
        print("[ERROR] 请指定 --date 或 --latest")
        sys.exit(1)

    # 加载持仓
    positions = []
    if args.positions:
        with open(args.positions, 'r', encoding='utf-8') as f:
            pos_data = json.load(f)
            positions = pos_data.get('holdings', pos_data)

    # 执行扫描
    print(f"[INFO] 扫描日期={date_str} 象限={args.quadrant} 模式={args.mode}")
    t0 = time.time()
    result = gen.generate(
        target_date=date_str,
        quadrant=args.quadrant,
        mode=args.mode,
        current_positions=positions,
        daily_trades=args.daily_trades,
        monthly_trades=args.monthly_trades,
        hot_cold_state=args.hot_cold
    )
    elapsed = time.time() - t0

    # 输出
    _print_summary(result, elapsed, args.verbose)

    if not args.print:
        path = gen.save_signals(result, date_str)
        print(f"\n[OK] 信号已保存: {path}")

    # 返回码: 有信号→0, 无信号→1
    return 0 if result['signals'] else 1


def _find_latest_date(gen):
    """从parquet文件中自动检测最新交易日。"""
    import pandas as pd
    import os

    daily_dir = gen.config['data']['daily_dir']
    for year in [2026, 2025]:
        f = os.path.join(daily_dir, f'daily_{year}.parquet')
        if os.path.exists(f):
            df = pd.read_parquet(f, columns=['trade_date'])
            dates = sorted(df['trade_date'].unique(), reverse=True)
            if len(dates) > 0:
                return str(dates[0])
    return None


def _print_summary(result, elapsed, verbose=False):
    """打印信号摘要。"""
    meta = result['meta']
    ms = result['market_summary']
    gs = ms['gate_stats']
    signals = result['signals']

    print(f"\n{'='*60}")
    print(f"  Promise v5.0 尾盘摸彩 · {meta['date']} · {meta['quadrant']}")
    print(f"  风险预算: {meta['risk_budget']}元 | 热手/冷手: {meta['hot_cold_state']}")
    print(f"{'='*60}")
    print(f"  全市场: {ms['total_stocks']}只")
    print(f"  门禁: 通过{gs['passed']} | T1淘汰{gs['t1_fail']} | T2淘汰{gs['t2_fail']} | 市场阻止{gs['market_block']}")
    print(f"  评分候选: {ms['candidates_scored']}只")
    print(f"  最终信号: {ms['signals_generated']}只")
    print(f"  耗时: {elapsed:.1f}s (引擎内部{meta['elapsed_seconds']}s)")
    print(f"{'='*60}")

    if result.get('warnings'):
        for w in result['warnings']:
            print(f"  [WARNING] {w}")

    if signals:
        print(f"\n  {'排名':<4} {'代码':<12} {'价格':>8} {'手数':>5} {'成本':>8} {'止损%':>7} {'评分':>8} {'信号'}")
        print(f"  {'-'*70}")
        for s in signals:
            print(f"  {s['rank']:<4} {s['code']:<12} {s['price']:>8.2f} {s['shares']:>5} "
                  f"{s['cost']:>8.0f} {s['stop_distance_pct']:>6.2%} {s['total_score']:>8.4f} "
                  f"{s['signal_type']}")

        if verbose:
            print(f"\n  因子明细:")
            for s in signals:
                fb = s['factor_breakdown']
                print(f"  {s['code']}: 184={fb['alpha184_reversal']:.3f} 120={fb['alpha120_vwap']:.3f} "
                      f"114={fb['alpha114_vol_vol']:.3f} 163={fb['alpha163_vol_vwap']:.3f} "
                      f"054={fb['alpha054_micro']:.3f} PA={fb['pa_bonus']:.3f} → {fb['total']:.3f}")
    else:
        print(f"\n  (无信号)")

    print()


if __name__ == '__main__':
    main()
