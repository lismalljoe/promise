# Promise v5.0 风控底线 · 韵衡硬编码
# 6项规则全部硬编码，不可通过config.json绕过
# 韵衡独立否决权：任一项不通过→禁止买入
# 2026-05-26

CAPITAL = 20000
MAX_POSITIONS = 3
MIN_CASH_RATIO = 0.10
MIN_CASH = int(CAPITAL * MIN_CASH_RATIO)            # 2000
SINGLE_CAP_RATIO = 0.25
SINGLE_CAP = int(CAPITAL * SINGLE_CAP_RATIO)        # 5000
MAX_LOSS_PER_TRADE = int(CAPITAL * 0.02)            # 400
CIRCUIT_BREAKER_RATIO = 0.82                        # -18%
DAILY_MAX_BUY = 1

# 申万行业映射 — 启动时从 tushare stock_basic 加载
import os as _os, csv as _csv
SHENWAN_SECTOR = {}
_industry_csv = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                               '数据', 'shenwan_industry.csv')
if _os.path.exists(_industry_csv):
    with open(_industry_csv, 'r', encoding='utf-8') as _f:
        for _row in _csv.DictReader(_f):
            code = _row.get('ts_code', '')
            industry = _row.get('industry', '').strip()
            if code and industry:
                SHENWAN_SECTOR[code] = industry
    print(f"  [风控] 申万行业映射加载: {len(SHENWAN_SECTOR)}只股票")


class RiskController:
    """风控底线控制器 — 硬编码，不可配置绕过"""

    def __init__(self):
        self.buy_count_today = 0
        self.breached = False
        self.breach_reason = ""

    # ---- 规则1：组合熔断 -18% ----
    def check_circuit_breaker(self, total_equity):
        """总权益 ≤ CAPITAL×0.82 → 熔断，全清，停止交易"""
        if total_equity <= CAPITAL * CIRCUIT_BREAKER_RATIO:
            self.breached = True
            self.breach_reason = f"熔断: 总权益{total_equity:.0f}≤{CAPITAL*CIRCUIT_BREAKER_RATIO:.0f}(-18%)"
            return False
        return True

    # ---- 规则2：以损定仓门禁 1%-5% ----
    def check_stop_distance(self, entry, stop):
        dist_pct = (entry - stop) / entry
        if dist_pct < 0.01 - 1e-9:  # epsilon防浮点边界误判
            return False, f"止损距离{dist_pct*100:.1f}%<1%门禁"
        if dist_pct > 0.05 + 1e-9:
            return False, f"止损距离{dist_pct*100:.1f}%>5%门禁"
        return True, ""

    def check_risk_per_trade(self, entry, stop, lots):
        """单笔最大亏损≤400元"""
        loss = (entry - stop) * lots * 100
        if loss > MAX_LOSS_PER_TRADE:
            return False, f"单笔亏损{loss:.0f}>{MAX_LOSS_PER_TRADE}上限"
        return True, ""

    # ---- 规则3：仓位上限 ≤3笔 ----
    def check_position_limit(self, current_positions):
        if len(current_positions) >= MAX_POSITIONS:
            return False, f"持仓{len(current_positions)}笔已达上限{MAX_POSITIONS}"
        return True, ""

    # ---- 规则4：板块集中度 同申万一级≤1只 ----
    def check_sector_concentration(self, code, current_positions):
        sector = SHENWAN_SECTOR.get(code, "")
        if not sector:
            return True, ""  # 未映射板块不阻塞（需人工审查）
        for pos in current_positions:
            pos_sector = SHENWAN_SECTOR.get(pos.get('code', ''), '')
            if pos_sector and pos_sector == sector:
                return False, f"板块{sector}已有{pos['code']}，禁重复买入{code}"
        return True, ""

    # ---- 规则5：现金底线 ≥10% ----
    def check_cash_floor(self, cash_after_trade):
        if cash_after_trade < MIN_CASH:
            return False, f"交易后现金{cash_after_trade:.0f}<{MIN_CASH}底线"
        return True, ""

    # ---- 规则6：日操作上限 ≤1笔主动买入 ----
    def check_daily_limit(self):
        if self.buy_count_today >= DAILY_MAX_BUY:
            return False, f"当日已买入{self.buy_count_today}笔达上限"
        return True, ""

    # ---- 综合检查（一次性过6关） ----
    def pre_trade_check(self, signal, current_positions, cash, total_equity):
        """
        买入前综合风控检查。
        返回 (passed, reasons[])  — 任何一项不通过=禁止买入。
        """
        results = []

        # R1 熔断
        if not self.check_circuit_breaker(total_equity):
            results.append(('R1_熔断', False, self.breach_reason))
            return False, results  # 熔断直接返回，无须后续检查

        # R2 以损定仓门禁
        entry, stop = signal.get('entry', 0), signal.get('stop', 0)
        dist_ok, dist_reason = self.check_stop_distance(entry, stop)
        results.append(('R2_止损距离', dist_ok, dist_reason))
        if dist_ok:
            lots = signal.get('lots', 0)
            risk_ok, risk_reason = self.check_risk_per_trade(entry, stop, lots)
            results.append(('R2_单笔风险', risk_ok, risk_reason))

        # R3 仓位上限
        pos_ok, pos_reason = self.check_position_limit(current_positions)
        results.append(('R3_仓位上限', pos_ok, pos_reason))

        # R4 板块集中度
        code = signal.get('code', '')
        sector_ok, sector_reason = self.check_sector_concentration(code, current_positions)
        results.append(('R4_板块集中度', sector_ok, sector_reason))

        # R5 现金底线
        cost = signal.get('cost', 0)
        cash_ok, cash_reason = self.check_cash_floor(cash - cost)
        results.append(('R5_现金底线', cash_ok, cash_reason))

        # R6 日操作上限
        daily_ok, daily_reason = self.check_daily_limit()
        results.append(('R6_日操作上限', daily_ok, daily_reason))

        passed = all(r[1] for r in results)
        return passed, results

    def record_buy(self):
        self.buy_count_today += 1

    def reset_daily(self):
        self.buy_count_today = 0

    def force_liquidate(self, positions, get_price_fn, date_str):
        """
        熔断强制清仓：按市价全清所有持仓。
        返回清仓后的现金和PnL汇总。
        """
        total_proceeds = 0
        liquidated = []
        for pos in positions[:]:
            price = get_price_fn(pos['code'], date_str)
            if price is None:
                continue
            proceeds = pos['lots'] * price * 100
            pnl = (price - pos['entry']) * pos['lots'] * 100
            total_proceeds += proceeds
            liquidated.append({**pos, 'sell_price': price, 'pnl': pnl})
            positions.remove(pos)
        return total_proceeds, liquidated
