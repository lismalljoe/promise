"""二元门禁系统 — Tier1资格筛选 + Tier2信号确认 + 市场闸门。

门禁是二元的(PASS/FAIL)，不产生分数。只有通过全部门禁的候选才能进入因子评分。
"""


class GateChecker:
    """二元门禁检查器。

    三层闸门:
        Market Gate: 市场象限允许该模式运行
        Tier 1:      基本生存条件(价格/流动性/波动率)
        Tier 2:      信号确认(趋势/量价关系)
    """

    def __init__(self, config):
        self.t1 = config['gates']['tier1_eligibility']
        self.t2 = config['gates']['tier2_signal']
        self.quadrant_limits = config['quadrant_limits']

    def market_gate(self, quadrant, mode='tail_scalp'):
        """市场闸门：当前象限是否允许该模式。

        裁决依据: Cycle 004 R3裁决1 — 震弱/熊市→追涨模式关闭，仅保留反弹。
        尾盘摸彩属于追涨类，仅在牛市/震强/震弱开放。熊市限1笔。
        """
        limits = self.quadrant_limits.get(quadrant)
        if limits is None:
            return False, f"未知象限: {quadrant}"
        max_slots = limits.get(mode, 0)
        if max_slots <= 0:
            return False, f"{quadrant}不允许{mode}模式"
        return True, str(max_slots)

    def tier1_eligibility(self, row):
        """Tier1 资格门禁：股票是否满足基本生存条件。

        全部A级数据(OHLCV):
          - 价格: 1 ≤ close ≤ 25 元 (1手≤2,500元)
          - 成交额: amount ≥ 50000千元 (5,000万元)
          - 波动率: HV20 ≥ 0.25
          - 换手率: ≥ 2%
          - ok标志: 数据充足(≥60交易日) + 无基础过滤排除

        Returns: (passed: bool, failures: list[str])
        """
        failures = []

        if not row.get('ok', False):
            failures.append('基础数据不足/已过滤')
            return False, failures

        # 创业板/科创板排除 (红线圈#34: 6条件满足前不碰688/300)
        code = str(row.get('ts_code', row.get('code', '')))
        if code.startswith('688') or code.startswith('300'):
            failures.append(f'创业板/科创板排除({code[:3]})')
            return False, failures

        # ST排除 (回测铁律#2: ST/退市剔除)
        if row.get('is_st', 0) == 1 or 'ST' in str(row.get('name', '')):
            failures.append(f'ST股排除')
            return False, failures

        if not (self.t1['price_min'] <= row['close'] <= self.t1['price_max']):
            failures.append(f"价格{row['close']:.2f}超出[{self.t1['price_min']}-{self.t1['price_max']}]")
            return False, failures

        if row['amount'] < self.t1['amount_min_千元']:
            failures.append(f"成交额{row['amount']:.0f}千元<{self.t1['amount_min_千元']}")
            return False, failures

        hv = row.get('hv20', 0)
        if pd.isna(hv) or hv < self.t1['hv20_min']:
            failures.append(f"HV20={hv:.3f}<{self.t1['hv20_min']}")
            return False, failures

        turnover = row.get('turnover_rate', row.get('turn_calc', 0))
        if pd.isna(turnover) or turnover < self.t1['turnover_min_pct']:
            failures.append(f"换手率={turnover:.2f}%<{self.t1['turnover_min_pct']}%")
            return False, failures

        return True, failures

    def tier2_signal(self, row):
        """Tier2 信号门禁：是否存在技术信号。

        至少满足以下之一:
          (A) close > MA20 (趋势对齐)
          (B) pct_chg > 0 AND vol_ratio > 1.0 (放量上涨)

        Returns: (passed: bool, signal_type: str)
        """
        close = row['close']
        ma20 = row.get('ma20', np.nan)
        pct_chg = row.get('pct_chg', 0)
        vol_ratio = row.get('vol_ratio', np.nan)

        has_trend = (not pd.isna(ma20)) and (close > ma20)
        has_momentum = (not pd.isna(pct_chg) and pct_chg > 0 and
                        not pd.isna(vol_ratio) and vol_ratio > 1.0)

        if has_trend and has_momentum:
            return True, 'trend+momentum'
        elif has_trend:
            return True, 'trend'
        elif has_momentum:
            return True, 'momentum'
        else:
            return False, 'no_signal'

    def check_all(self, row, quadrant, mode='tail_scalp'):
        """全部门禁检查。

        Returns: (passed: bool, reason: str, metadata: dict)
          metadata包含: quadrant_slots, signal_type, failures
        """
        # Market gate
        passed, msg = self.market_gate(quadrant, mode)
        if not passed:
            return False, msg, {'quadrant_slots': 0}

        max_slots = int(msg)

        # Tier 1
        passed, failures = self.tier1_eligibility(row)
        if not passed:
            return False, 'T1: ' + '; '.join(failures), {
                'quadrant_slots': max_slots,
                't1_failures': failures
            }

        # Tier 2
        passed, signal_type = self.tier2_signal(row)
        if not passed:
            return False, f'T2: 无信号 (close<=MA20且无放量上涨)', {
                'quadrant_slots': max_slots,
                'signal_type': signal_type
            }

        return True, 'PASS', {
            'quadrant_slots': max_slots,
            'signal_type': signal_type
        }


import numpy as np  # noqa (用于 tier2 的 np.nan)
import pandas as pd  # noqa
