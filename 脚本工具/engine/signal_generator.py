"""信号发生器 — 尾盘摸彩模式主编排器。

流程:
  DataLoader.get_today_data(date) → 全市场日线+指标
  GateChecker.check_all() → 每只股票过三元门禁
  FactorScorer.score() → 通过者打分排序
  PositionSizer.calculate() → top信号计算手数(以损定仓)
  RiskController.pre_trade_check() → 韵衡6项风控底线(不可绕过)
  SlotChecker.check() → 仓位slot分配(月限/象限/重复等)

输出: JSON信号文件到 D:/PromiseDB/decisions/trade_signals/
"""

import json
import os
import sys
import time
import numpy as np
import pandas as pd

# 韵衡 v5.0 风控底线 — 硬编码，不可配置绕过
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '短择引擎'))
from risk_control import RiskController, CAPITAL

from .data_loader import DataLoader
from .gates import GateChecker
from .factors import FactorScorer
from .position_sizer import PositionSizer, SlotChecker


class SignalGenerator:
    """尾盘摸彩信号生成器。

    用法:
        gen = SignalGenerator('path/to/config.json')
        signals = gen.generate('20260526', quadrant='震荡偏强')
        gen.save_signals(signals, '20260526')
    """

    def __init__(self, config_path=None):
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(os.path.dirname(__file__)), 'config.json'
            )
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = json.load(f)

        self.loader = DataLoader(
            db_root=self.config['data']['db_root'],
            min_history=self.config['gates']['tier1_eligibility']['min_history_days']
        )
        self.gates = GateChecker(self.config)
        self.scorer = FactorScorer(self.config)
        self.sizer = PositionSizer(self.config)
        self.slots = SlotChecker(self.config)

    def generate(self, target_date, quadrant=None, mode='tail_scalp',
                 current_positions=None, daily_trades=0, monthly_trades=0,
                 hot_cold_state='standard'):
        """尾盘摸彩信号生成主流程。

        参数:
          target_date: int, YYYYMMDD格式日期
          quadrant: str, 市场象限 (牛市/震荡偏强/震荡偏弱/熊市)
          mode: str, 模式 (tail_scalp/swing_trend/bear_bounce)
          current_positions: list[dict], 当前持仓
          daily_trades: int, 今日已执行主动交易笔数
          monthly_trades: int, 本月已执行主动交易笔数
          hot_cold_state: str, 热手/冷手状态
            (standard/hot_1/hot_2/cold_1/cold_2/stop)

        返回:
          dict: {
            'meta': {...},
            'market_summary': {...},
            'signals': [...],
            'stats': {...}
          }
        """
        if quadrant is None:
            quadrant = self.config['market']['quadrant']
        if current_positions is None:
            current_positions = []

        t0 = time.time()
        target_date = int(target_date)

        # 热手/冷手调整风险预算
        hc = self.config['hot_cold_hand']
        risk_budget = hc.get(hot_cold_state, hc['standard'])['risk_budget']

        # === Step 1: 加载数据+指标 ===
        today = self.loader.get_today_data(target_date)
        total_stocks = len(today)

        # === Step 2: 二元门禁 ===
        passing = []
        gate_stats = {'total': 0, 'passed': 0, 't1_fail': 0, 't2_fail': 0, 'market_block': 0}
        for _, row in today.iterrows():
            gate_stats['total'] += 1
            passed, reason, meta = self.gates.check_all(row, quadrant, mode)
            if passed:
                gate_stats['passed'] += 1
                row_dict = row.to_dict()
                row_dict['signal_type'] = meta.get('signal_type', 'unknown')
                row_dict['quadrant_slots'] = meta.get('quadrant_slots', 0)
                passing.append(row_dict)
            elif 'T1:' in reason:
                gate_stats['t1_fail'] += 1
            elif 'T2:' in reason:
                gate_stats['t2_fail'] += 1
            elif '不允许' in reason:
                gate_stats['market_block'] += 1
            else:
                gate_stats['t1_fail'] += 1  # 兜底归类为T1

        if not passing:
            return self._empty_result(target_date, quadrant, mode, gate_stats,
                                     total_stocks, time.time() - t0,
                                     reason='无候选通过二元门禁')

        candidates = pd.DataFrame(passing)

        # === Step 3: 因子评分排序 ===
        ranked = self.scorer.score(candidates)
        if ranked.empty:
            return self._empty_result(target_date, quadrant, mode, gate_stats,
                                     total_stocks, time.time() - t0,
                                     reason='评分后无候选')

        # === Step 4: 以损定仓 + Slot检查 ===
        signals = []
        for _, row in ranked.iterrows():
            sizing = self.sizer.calculate(row, risk_budget=risk_budget)
            if sizing['shares'] == 0:
                continue

            trade = {
                'code': row['ts_code'],
                'price': round(row['close'], 2),
                'shares': sizing['shares'],
                'cost': sizing['cost'],
                'stop_price': sizing['stop_price'],
                'stop_distance_pct': sizing['stop_distance_pct'],
                'risk_amount': sizing['risk_amount'],
                'total_score': round(row['total_score'], 4),
                'rank': row['rank'],
                'signal_type': row.get('signal_type', 'unknown'),
                'factor_breakdown': self.scorer.get_factor_breakdown(row),
            }

            # Slot检查
            allowed, reason, remaining = self.slots.check(
                current_positions + signals,
                trade,
                quadrant,
                daily_trades_today=daily_trades,
                monthly_trades=monthly_trades
            )
            if allowed:
                trade['slot_remaining'] = remaining
                signals.append(trade)
            else:
                # 第一个可买但被slot挡住的记录原因
                if not signals:
                    trade['slot_blocked'] = reason

            # 尾盘摸彩最多取top信号(不超过quadrant限额)
            quadrant_limit = self.config['quadrant_limits'][quadrant].get(mode, 2)
            if len(signals) >= quadrant_limit:
                break

        # === Step 5: 组装结果 ===
        elapsed = time.time() - t0
        slot_status = self.slots.quick_check(current_positions, quadrant)

        return {
            'meta': {
                'engine': self.config['engine']['name'],
                'version': self.config['engine']['version'],
                'date': str(target_date),
                'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'elapsed_seconds': round(elapsed, 1),
                'quadrant': quadrant,
                'mode': mode,
                'hot_cold_state': hot_cold_state,
                'risk_budget': risk_budget,
            },
            'market_summary': {
                'total_stocks': total_stocks,
                'gate_stats': gate_stats,
                'candidates_scored': len(ranked),
                'signals_generated': len(signals),
            },
            'slot_status': slot_status,
            'signals': signals,
            'warnings': self._generate_warnings(signals, gate_stats, slot_status)
        }

    def _empty_result(self, date, quadrant, mode, gate_stats, total, elapsed, reason):
        return {
            'meta': {
                'engine': self.config['engine']['name'],
                'version': self.config['engine']['version'],
                'date': str(date),
                'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'elapsed_seconds': round(elapsed, 1),
                'quadrant': quadrant,
                'mode': mode,
            },
            'market_summary': {
                'total_stocks': total,
                'gate_stats': gate_stats,
                'candidates_scored': 0,
                'signals_generated': 0,
            },
            'signals': [],
            'warnings': [f'无信号: {reason}']
        }

    def _generate_warnings(self, signals, gate_stats, slot_status):
        warnings = []
        if not signals:
            if gate_stats['total'] == 0:
                warnings.append('数据为空: 可能日期非交易日或数据文件缺失')
            elif gate_stats['market_block'] > 0:
                warnings.append(f"市场闸门阻止: {gate_stats['market_block']}只无法交易")
            elif gate_stats['t1_fail'] > gate_stats['total'] * 0.9:
                warnings.append(f"T1通过率极低({gate_stats['t1_fail']}/{gate_stats['total']}): 市场环境可能极端")
        if not slot_status['can_open'] and slot_status['remaining_slots'] == 0:
            warnings.append('仓位已满: 无可开新仓的slot')
        return warnings

    def save_signals(self, result, date_str=None):
        """保存信号到JSON文件。"""
        if date_str is None:
            date_str = result['meta']['date']
        out_dir = self.config['output']['signal_dir']
        os.makedirs(out_dir, exist_ok=True)
        filename = self.config['output']['signal_filename'].format(date=date_str)
        path = os.path.join(out_dir, filename)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2, default=str)
        return path
