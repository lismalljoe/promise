"""以损定仓 + 仓位Slot检查。

以损定仓:
  单笔最大亏损 = 400元 (20000×2%)
  止损距离 = ATR(14)/close (ATR动态止损, Cycle 004 R3裁决2)
  可买手数 = 风险预算 ÷ (止损距离 × 100股)
  门禁: 1% < 止损距离 < 5%

仓位Slot检查:
  总持仓 ≤ 3笔
  同申万一级行业 ≤ 1只
  现金 ≥ 10%
  日操作 ≤ 1笔主动
  单只 ≤ 25% (5000元)
  四象限仓位上限约束
"""

import math
import numpy as np
import pandas as pd


class PositionSizer:
    """以损定仓计算器。

    基于ATR动态止损计算合理手数。门禁外的候选直接丢弃。
    """

    def __init__(self, config):
        self.risk = config['risk']
        self.pos = config['position']
        self.lot_size = self.pos['lot_size']
        self.quadrant_limits = config['quadrant_limits']

    def calculate(self, row, risk_budget=None):
        """计算单只股票的可买手数。

        参数:
          row: 候选股票行(Series), 需含 close, atr14
          risk_budget: 可选，覆盖默认400元(热手/冷手调整)

        返回:
          dict: {
            'shares': int,        # 建议手数(100的整数倍, 0=不可买)
            'stop_price': float,  # 止损价
            'stop_distance_pct': float,  # 止损距离%
            'cost': float,        # 预估成本(含手续费+滑点)
            'risk_amount': float, # 风险金额
            'reason': str,        # 若shares=0, 说明原因
          }
        """
        close = row['close']
        atr = row.get('atr14', np.nan)

        if pd.isna(atr) or atr <= 0:
            return self._reject('ATR数据缺失')

        budget = risk_budget if risk_budget is not None else self.risk['per_trade_risk']
        multiplier = self.risk['atr_multiplier']

        stop_price = close - atr * multiplier
        stop_distance_pct = (close - stop_price) / close

        # 门禁检查
        if stop_distance_pct < self.risk['stop_distance_min_pct']:
            return self._reject(
                f"止损距离{stop_distance_pct:.2%}<{self.risk['stop_distance_min_pct']:.0%}"
            )
        if stop_distance_pct > self.risk['stop_distance_max_pct']:
            return self._reject(
                f"止损距离{stop_distance_pct:.2%}>{self.risk['stop_distance_max_pct']:.0%}"
            )

        # 手数 = 风险预算 / (止损距离 × 股价) / 100股
        risk_per_share = stop_distance_pct * close
        raw_shares = budget / risk_per_share
        lots = int(raw_shares / self.lot_size)
        shares = lots * self.lot_size

        if shares < self.lot_size:
            return self._reject(f"计算手数={raw_shares:.0f}股<{self.lot_size}股")

        # 单只上限检查 (25% × 20000 = 5000元)
        max_cost = self.risk['capital'] * self.pos['max_single_pct']
        cost_est = shares * close * 1.0013  # 含手续费+滑点
        while cost_est > max_cost and shares >= self.lot_size:
            shares -= self.lot_size
            cost_est = shares * close * 1.0013

        if shares < self.lot_size:
            return self._reject(f"受单只上限约束({max_cost:.0f}元)后<1手")

        return {
            'shares': shares,
            'stop_price': round(stop_price, 2),
            'stop_distance_pct': round(stop_distance_pct, 4),
            'cost': round(cost_est, 2),
            'risk_amount': round(budget, 2),
            'reason': 'OK'
        }

    def _reject(self, reason):
        return {
            'shares': 0, 'stop_price': 0.0, 'stop_distance_pct': 0.0,
            'cost': 0.0, 'risk_amount': 0.0, 'reason': reason
        }


class SlotChecker:
    """仓位Slot检查器。

    确保新开仓不违反持仓约束。
    """

    def __init__(self, config):
        self.pos = config['position']
        self.quadrant_limits = config['quadrant_limits']

    def check(self, current_positions, new_trade, quadrant, daily_trades_today=0,
              monthly_trades=0):
        """检查是否允许新开仓。

        参数:
          current_positions: list[dict], 当前持仓 [{code, industry, cost, mode, ...}]
          new_trade: dict, {code, cost, industry, mode, ...}
          quadrant: str, 当前市场象限
          daily_trades_today: int, 今日已执行主动交易笔数(卖出不计, #7修正)
          monthly_trades: int, 本月已执行主动交易笔数

        返回:
          (allowed: bool, reason: str, remaining_slots: int)
        """
        # 1. 日操作上限 (仅主动买入计, R3裁决1.6 — 卖出不计)
        if daily_trades_today >= self.pos['max_daily_trades']:
            return False, f"今日已达{self.pos['max_daily_trades']}笔主动交易上限", 0

        # 2. 月操作上限
        if monthly_trades >= self.pos['max_monthly_trades']:
            return False, f"本月已达{self.pos['max_monthly_trades']}笔上限", 0

        # 3. 总持仓笔数上限
        current_count = len(current_positions)
        if current_count >= self.pos['max_total']:
            return False, f"持仓已达{self.pos['max_total']}笔上限", 0

        # 4. 四象限总仓位上限
        limits = self.quadrant_limits.get(quadrant, {})
        max_cap_pct = limits.get('max_cap_pct', 0.70)
        current_cap_used = sum(p.get('cost', 0) for p in current_positions)
        total_after = current_cap_used + new_trade['cost']
        max_cap_amount = self.pos.get('capital', 20000) * max_cap_pct
        if total_after > max_cap_amount:
            return False, (
                f"超象限仓位上限: 当前{current_cap_used:.0f}+{new_trade['cost']:.0f}="
                f"{total_after:.0f}>{max_cap_amount:.0f}({max_cap_pct:.0%})"
            ), current_count

        # 5. 现金底线 (10% = 2000元)
        capital = self.pos.get('capital', 20000)
        cash_after = capital - current_cap_used - new_trade['cost']
        if cash_after < capital * self.pos['min_cash_pct']:
            return False, (
                f"超现金底线: 剩余{cash_after:.0f}<"
                f"{capital*self.pos['min_cash_pct']:.0f}({self.pos['min_cash_pct']:.0%})"
            ), current_count

        # 6. 同行业上限 (申万一级≤1只)
        if new_trade.get('industry'):
            same_industry = [
                p for p in current_positions
                if p.get('industry') == new_trade['industry']
            ]
            if same_industry:
                return False, (
                    f"同行业({new_trade['industry']})已有持仓: "
                    f"{[p['code'] for p in same_industry]}"
                ), current_count

        # 7. 同一标的不能重复买
        existing_codes = {p['code'] for p in current_positions}
        if new_trade['code'] in existing_codes:
            return False, f"已持有{new_trade['code']},不重复买入", current_count

        remaining = self.pos['max_total'] - current_count - 1
        return True, 'OK', remaining

    def quick_check(self, current_positions, quadrant):
        """快速检查：是否还有仓位空间(不涉及具体交易)。"""
        limits = self.quadrant_limits.get(quadrant, {})
        max_cap_pct = limits.get('max_cap_pct', 0.70)
        current_count = len(current_positions)
        current_cap_used = sum(p.get('cost', 0) for p in current_positions)
        capital = self.pos.get('capital', 20000)

        max_slots = self.pos['max_total']
        remaining_slots = max(0, max_slots - current_count)
        remaining_cap = max(0, capital * max_cap_pct - current_cap_used)
        cash_remaining = capital - current_cap_used

        return {
            'total_slots': max_slots,
            'used_slots': current_count,
            'remaining_slots': remaining_slots,
            'max_cap': capital * max_cap_pct,
            'used_cap': current_cap_used,
            'remaining_cap': remaining_cap,
            'cash_remaining': cash_remaining,
            'can_open': (remaining_slots > 0 and
                         remaining_cap > 0 and
                         cash_remaining >= capital * self.pos['min_cash_pct'])
        }
