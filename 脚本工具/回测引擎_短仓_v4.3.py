#!/usr/bin/env python3
"""
Promise v4.3 短仓网格回测引擎
==============================
验证短择策略核心假设：动态间距 > 固定间距、趋势过滤减少破网。

数据：日线OHLCV（etf_{code}_daily.json）
精度：日线high/low判断网格触发，保守假设日内序列
周期：支持20年（2006-2026）

A/B对比模式：
  A组(基准): 固定间距2.5%/8% + 无趋势过滤 + 无回落确认
  B组(升级): 动态间距(HV锚定) + ADX/MA趋势过滤 + 回落确认

运行：
  python3 回测引擎_短仓_v4.3.py --code sh510050          # 单标的
  python3 回测引擎_短仓_v4.3.py --code sh510050 --ab      # A/B对比
  python3 回测引擎_短仓_v4.3.py --all --ab                 # 全部候选
"""

import json
import math
import os
import sys
import io
# Windows GBK兼容：强制UTF-8输出
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional

# ============================================================
# 配置
# ============================================================
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "数据", "ETF日线")
INITIAL_CAPITAL = 4000          # 短仓总资金4份×¥1000
LOT_UNIT = 100                  # A股1手=100股
MAX_LOTS_PER_TRADE = 1          # 每轮最多1手（¥500上限）
MAX_ROUNDS_PER_DAY = 2          # 每日最多2轮
POSITION_CAP = 2000             # 单只上限¥2,000
TRANSACTION_COST = 0.0003       # 佣金0.03%
SLIPPAGE = 0.001                # 滑点0.1%（网格对滑点敏感）
STAMP_TAX_SELL = 0.0005         # 卖出印花税0.05%（ETF免，个股有）
GRID_STOP_LOSS = -0.12          # 单只浮亏-12%→全清
HARD_STOP_LOSS = -0.05          # 跌破网格下限-5%→全清

# 基准组参数（当前v4.2）
BASELINE_PARAMS = {
    "grid_spacing_1": 0.025,     # 第一层2.5%
    "grid_spacing_2": 0.08,      # 第二层8%
    "trend_filter": False,       # 无趋势过滤
    "pullback_confirm": False,   # 无回落确认
    "dynamic_spacing": False,    # 非动态
    "monthly_update": False,     # 不月度更新参数
}

# 升级组参数（v4.3建议）
UPGRADED_PARAMS = {
    "dynamic_spacing": True,     # 动态间距(HV锚定)
    "trend_filter": True,        # ADX+MA趋势过滤
    "pullback_confirm": True,    # 回落0.5%确认
    "monthly_update": True,      # 每月用近60日HV更新间距
    "hv_window": 60,
    "adx_threshold": 25,
    "ma_short": 20,
    "ma_long": 60,
    "pullback_pct": 0.005,       # 0.5%
    "qdii_spacing_mult": 1.2,    # T1港股QDII间距×1.2
}

# 短仓候选标的信息
SHORT_CANDIDATES = {
    # === 长历史验证组 ===
    "sh510050": {"name": "上证50ETF", "category": "宽基", "is_qdii": False},
    "sh510880": {"name": "红利ETF", "category": "主题", "is_qdii": False},
    "sh510300": {"name": "沪深300ETF", "category": "宽基", "is_qdii": False},
    "sz159915": {"name": "创业板ETF", "category": "宽基", "is_qdii": False},
    "sh512880": {"name": "证券ETF", "category": "行业", "is_qdii": False},
    "sh512660": {"name": "军工ETF", "category": "行业", "is_qdii": False},
    # === 目标应用组 ===
    "sh588000": {"name": "科创50ETF", "category": "宽基", "is_qdii": False},
    "sh516880": {"name": "芯片ETF", "category": "行业", "is_qdii": False},
    "sh512100": {"name": "中证1000ETF", "category": "宽基", "is_qdii": False},
    "sh513180": {"name": "恒生科技ETF", "category": "跨境", "is_qdii": True},
}


@dataclass
class DayBar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class GridState:
    """网格持仓状态"""
    in_position: bool = False
    shares: int = 0
    avg_cost: float = 0.0
    buy_date: str = ""
    grid_low: float = 0.0     # 当前网格下界
    grid_mid: float = 0.0     # 网格中轴（成本基准）
    grid_high: float = 0.0    # 当前网格上界
    round_today: int = 0      # 今日已执行轮数
    total_trades: int = 0
    total_wins: int = 0
    realized_pnl: float = 0.0
    max_drawdown_pct: float = 0.0  # 该标的峰值回撤


class GridBacktest:
    """短仓网格回测引擎"""

    def __init__(self, params: dict, capital: float = INITIAL_CAPITAL):
        self.params = params
        self.initial_capital = capital
        self.cash = capital
        self.state = GridState()
        self.trade_log: List[dict] = []
        self.daily_equity: List[dict] = []
        self.peak_equity = capital
        self._reset_indicators()

    def _reset_indicators(self):
        self.ma20 = []
        self.ma60 = []
        self.adx_vals = []
        self.hv_60_vals = []

    def load_data(self, code: str) -> List[DayBar]:
        """加载ETF日线数据"""
        # 去掉sh/sz前缀（文件名格式：etf_510050_daily.json）
        clean_code = code.replace("sh", "").replace("sz", "")
        filepath = os.path.join(DATA_DIR, f"etf_{clean_code}_daily.json")
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"数据文件不存在: {filepath}")

        with open(filepath, "r", encoding="utf-8") as f:
            raw = json.load(f)

        bars = []
        for r in raw:
            bars.append(DayBar(
                date=r["date"],
                open=float(r["open"]),
                high=float(r["high"]),
                low=float(r["low"]),
                close=float(r["close"]),
                volume=float(r.get("volume", 0)),
            ))
        return bars

    def calc_indicators(self, bars: List[DayBar], idx: int):
        """计算指定日期的技术指标（只用idx及之前的数据）"""
        closes = [b.close for b in bars[:idx + 1]]
        highs = [b.high for b in bars[:idx + 1]]
        lows = [b.low for b in bars[:idx + 1]]

        # MA20, MA60
        ma20 = sum(closes[-20:]) / min(20, len(closes)) if len(closes) >= 20 else closes[-1]
        ma60 = sum(closes[-60:]) / min(60, len(closes)) if len(closes) >= 60 else closes[-1]

        # 60日历史波动率（年化）
        hv60 = 0.25  # 默认25%
        if len(closes) >= 60:
            returns = []
            for i in range(len(closes) - 60, len(closes) - 1):
                if closes[i] > 0:
                    returns.append(math.log(closes[i + 1] / closes[i]))
            if returns:
                std = 0.0
                mean_r = sum(returns) / len(returns)
                for r in returns:
                    std += (r - mean_r) ** 2
                std = math.sqrt(std / (len(returns) - 1)) if len(returns) > 1 else std
                hv60 = std * math.sqrt(252)

        # 20日HV
        hv20 = hv60
        if len(closes) >= 20:
            returns = []
            for i in range(len(closes) - 20, len(closes) - 1):
                if closes[i] > 0:
                    returns.append(math.log(closes[i + 1] / closes[i]))
            if returns and len(returns) > 1:
                std = 0.0
                mean_r = sum(returns) / len(returns)
                for r in returns:
                    std += (r - mean_r) ** 2
                std = math.sqrt(std / (len(returns) - 1))
                hv20 = std * math.sqrt(252)

        # ADX(14) 简化版
        adx = 20.0  # 默认
        if len(closes) >= 28:
            tr_list = []
            dm_plus_list = []
            dm_minus_list = []
            for i in range(idx - 27, idx + 1):
                if i < 1:
                    continue
                h, l, pc = highs[i], lows[i], closes[i - 1] if i > 0 else closes[i]
                tr = max(h - l, abs(h - pc), abs(l - pc))
                tr_list.append(tr)
                up_move = h - highs[i - 1]
                down_move = lows[i - 1] - l
                dm_plus_list.append(up_move if up_move > down_move and up_move > 0 else 0)
                dm_minus_list.append(down_move if down_move > up_move and down_move > 0 else 0)

            if len(tr_list) >= 14:
                atr14 = sum(tr_list[-14:]) / 14
                if atr14 > 0:
                    sm_dm_plus = sum(dm_plus_list[-14:])
                    sm_dm_minus = sum(dm_minus_list[-14:])
                    di_plus = (sm_dm_plus / 14) / atr14 * 100
                    di_minus = (sm_dm_minus / 14) / atr14 * 100
                    dx = abs(di_plus - di_minus) / (di_plus + di_minus) * 100 if (di_plus + di_minus) > 0 else 0
                    adx = dx

        return {
            "ma20": ma20, "ma60": ma60,
            "hv60": hv60, "hv20": hv20,
            "adx": adx,
            "close": closes[-1],
        }

    def calc_grid_spacing(self, hv60: float, is_qdii: bool = False) -> Tuple[float, float]:
        """根据波动率计算动态网格间距"""
        if self.params.get("dynamic_spacing"):
            spacing_1 = hv60 * 1.5 / math.sqrt(252)
            spacing_1 = max(0.015, min(0.05, spacing_1))  # 限制1.5%-5%
        else:
            spacing_1 = self.params.get("grid_spacing_1", 0.025)

        if is_qdii and self.params.get("dynamic_spacing"):
            spacing_1 *= self.params.get("qdii_spacing_mult", 1.2)

        spacing_2 = spacing_1 * 3  # 第二层=第一层×3
        return spacing_1, spacing_2

    def check_trend_filter(self, indic: dict, prev_indic: Optional[dict] = None) -> Tuple[bool, str]:
        """趋势过滤：判断是否为震荡市"""
        if not self.params.get("trend_filter"):
            return True, "无过滤"

        ma20, ma60 = indic["ma20"], indic["ma60"]
        adx = indic["adx"]

        reasons = []

        # ADX检查
        if adx > self.params.get("adx_threshold", 25):
            reasons.append(f"ADX={adx:.1f}>25(强趋势)")

        # MA方向一致性
        if prev_indic:
            prev_ma20 = prev_indic.get("ma20", ma20)
            prev_ma60 = prev_indic.get("ma60", ma60)
            ma20_up = ma20 > prev_ma20
            ma60_up = ma60 > prev_ma60
            if ma20_up == ma60_up:  # 同向
                direction = "向上" if ma20_up else "向下"
                reasons.append(f"MA20/60同向{direction}")

        if reasons:
            return False, " | ".join(reasons)
        return True, "震荡确认"

    def daily_grid_check(self, bar: DayBar, indic: dict) -> List[dict]:
        """每日检查网格触发，返回触发列表（保守假设日内序列）"""
        triggers = []
        if self.state.round_today >= MAX_ROUNDS_PER_DAY:
            return triggers

        spacing_1, spacing_2 = self.calc_grid_spacing(indic["hv60"], False)
        remaining = MAX_ROUNDS_PER_DAY - self.state.round_today
        price = bar.close

        if self.state.in_position:
            # 持仓中：检查卖出触发
            sell_target_1 = self.state.avg_cost * (1 + spacing_1)
            sell_target_2 = self.state.avg_cost * (1 + spacing_2)
            stop_loss_price = self.state.avg_cost * (1 + GRID_STOP_LOSS)

            # 保守假设：如果high和low都触发了，假设先触low（亏损方向）
            # 即：先检查止损→再检查卖出

            # 止损检查（日内）
            if bar.low <= stop_loss_price:
                exec_price = stop_loss_price
                if self.params.get("pullback_confirm"):
                    # 有回落确认：触线后需要反弹确认，但止损不等待
                    pass
                triggers.append({"type": "sell", "reason": "硬止损-12%", "price": exec_price})

            elif bar.low <= self.state.grid_low * (1 + HARD_STOP_LOSS):
                # 跌破网格下限-5%
                exec_price = self.state.grid_low * (1 + HARD_STOP_LOSS)
                triggers.append({"type": "sell", "reason": "跌破下限-5%", "price": exec_price})

            else:
                # 第一层卖出触发
                if bar.high >= sell_target_1:
                    if self.params.get("pullback_confirm"):
                        exec_price = sell_target_1  # 触线回落确认→在触发价执行
                    else:
                        exec_price = sell_target_1
                    triggers.append({"type": "sell", "reason": f"触第一层+{spacing_1*100:.1f}%", "price": exec_price})

        else:
            # 空仓中：检查买入触发
            if not self.state.grid_low or not self.state.grid_high:
                # 首次建仓：以当前价为中轴建立网格
                spacing_1, spacing_2 = self.calc_grid_spacing(indic["hv60"], False)
                mid = price
                low = mid * (1 - spacing_1)
                high = mid * (1 + spacing_1)
                self.state.grid_mid = mid
                self.state.grid_low = low
                self.state.grid_high = high

            # 买入触发
            if bar.low <= self.state.grid_low:
                if self.params.get("pullback_confirm"):
                    # 触线+反弹0.5%确认
                    if bar.close > bar.low * (1 + self.params.get("pullback_pct", 0.005)):
                        exec_price = self.state.grid_low
                        triggers.append({"type": "buy", "reason": "触下限+反弹确认", "price": exec_price})
                else:
                    exec_price = self.state.grid_low
                    triggers.append({"type": "buy", "reason": "触下限", "price": exec_price})

        return triggers[:remaining]

    def execute_trigger(self, trigger: dict, bar: DayBar, date: str) -> None:
        """执行触发"""
        price = trigger["price"]
        lots = min(MAX_LOTS_PER_TRADE, self.state.round_today + 1) if trigger["type"] == "buy" else (self.state.shares // LOT_UNIT if self.state.shares > 0 else 1)
        shares = lots * LOT_UNIT
        cost = price * shares
        cost_with_fee = cost * (1 + TRANSACTION_COST + SLIPPAGE)

        if trigger["type"] == "buy":
            if self.cash < cost_with_fee:
                return  # 钱不够，跳过
            if self.state.in_position:
                return  # 已有持仓，不重复买

            self.cash -= cost_with_fee
            self.state.in_position = True
            self.state.shares = shares
            self.state.avg_cost = price
            self.state.buy_date = date
            self.state.round_today += 1
            self.state.total_trades += 1

            # 买入后重新设定网格
            self.state.grid_mid = price
            self.state.grid_low = price * (1 - 0.025)
            self.state.grid_high = price * (1 + 0.025)

            self.trade_log.append({
                "date": date, "action": "BUY", "price": round(price, 4),
                "shares": shares, "cost": round(cost_with_fee, 2),
                "reason": trigger["reason"], "cash_after": round(self.cash, 2),
            })

        elif trigger["type"] == "sell":
            if not self.state.in_position:
                return

            sell_shares = min(self.state.shares, shares)
            revenue = price * sell_shares * (1 - TRANSACTION_COST - SLIPPAGE - STAMP_TAX_SELL)
            pnl = revenue - (self.state.avg_cost * sell_shares * (1 + TRANSACTION_COST + SLIPPAGE))

            self.cash += revenue
            self.state.in_position = False
            self.state.realized_pnl += pnl
            self.state.round_today += 1
            self.state.total_trades += 1
            if pnl > 0:
                self.state.total_wins += 1

            self.trade_log.append({
                "date": date, "action": "SELL", "price": round(price, 4),
                "shares": sell_shares, "revenue": round(revenue, 2),
                "pnl": round(pnl, 2), "reason": trigger["reason"],
                "cash_after": round(self.cash, 2),
            })

            # 重置网格
            self.state.grid_low = 0
            self.state.grid_high = 0
            self.state.grid_mid = 0

    def run(self, code: str, start_date: str = "2006-01-01",
            end_date: str = "2026-05-22", verbose: bool = False) -> dict:
        """运行单标的回测"""
        bars = self.load_data(code)
        info = SHORT_CANDIDATES.get(code, {"name": code, "category": "未知", "is_qdii": False})

        # 过滤日期范围
        bars = [b for b in bars if start_date <= b.date <= end_date]
        if len(bars) < 120:
            return {"error": f"数据不足（{len(bars)}条，需≥120条）", "code": code}

        self.cash = self.initial_capital
        self.state = GridState()
        self.trade_log = []
        self.daily_equity = []
        self.peak_equity = self.initial_capital

        prev_indic = None
        prev_month = ""

        for i, bar in enumerate(bars):
            if i < 60:  # 需要60天预热
                continue

            # 每日重置轮数
            self.state.round_today = 0

            # 计算指标
            indic = self.calc_indicators(bars, i)

            # 月度参数更新
            current_month = bar.date[:7]
            if self.params.get("monthly_update") and current_month != prev_month:
                prev_month = current_month
                # 月度更新含义：重算HV影响下次网格间距设定
                # 此处HV已是滚动计算，无需额外操作

            # 趋势过滤
            range_ok, filter_reason = self.check_trend_filter(indic, prev_indic)
            prev_indic = indic

            if not range_ok:
                # 趋势市中：已有仓位→检查是否需要平仓；空仓→跳过
                if self.state.in_position:
                    # 趋势市中持有仓位→按收盘价平仓
                    exit_price = bar.close
                    revenue = exit_price * self.state.shares * (1 - TRANSACTION_COST - SLIPPAGE - STAMP_TAX_SELL)
                    pnl = revenue - (self.state.avg_cost * self.state.shares * (1 + TRANSACTION_COST + SLIPPAGE))
                    self.cash += revenue
                    self.state.realized_pnl += pnl
                    self.state.in_position = False
                    self.state.total_trades += 1
                    if pnl > 0:
                        self.state.total_wins += 1
                    self.trade_log.append({
                        "date": bar.date, "action": "SELL", "price": round(exit_price, 4),
                        "shares": self.state.shares, "revenue": round(revenue, 2),
                        "pnl": round(pnl, 2), "reason": f"趋势退出({filter_reason})",
                        "cash_after": round(self.cash, 2),
                    })
                # 跳过今日交易
            else:
                # 震荡市：正常网格
                triggers = self.daily_grid_check(bar, indic)
                for t in triggers:
                    self.execute_trigger(t, bar, bar.date)

            # 日终估值
            pos_value = 0
            if self.state.in_position:
                pos_value = self.state.shares * bar.close
            total_equity = self.cash + pos_value
            if total_equity > self.peak_equity:
                self.peak_equity = total_equity

            dd_pct = (total_equity - self.peak_equity) / self.peak_equity if self.peak_equity > 0 else 0
            if dd_pct < self.state.max_drawdown_pct:
                self.state.max_drawdown_pct = dd_pct

            self.daily_equity.append({
                "date": bar.date,
                "total": round(total_equity, 2),
                "cash": round(self.cash, 2),
                "position_value": round(pos_value, 2),
                "in_position": self.state.in_position,
            })

        # 最终平仓（如果还持有）
        if self.state.in_position:
            last_price = bars[-1].close
            revenue = last_price * self.state.shares * (1 - TRANSACTION_COST - SLIPPAGE - STAMP_TAX_SELL)
            pnl = revenue - (self.state.avg_cost * self.state.shares * (1 + TRANSACTION_COST + SLIPPAGE))
            self.state.realized_pnl += pnl
            self.cash += revenue

        # 统计
        final_equity = self.cash
        total_return = (final_equity - self.initial_capital) / self.initial_capital
        years = max(1, len(bars) / 252)
        annual_return = (final_equity / self.initial_capital) ** (1 / years) - 1

        winning_trades = sum(1 for t in self.trade_log if t["action"] == "SELL" and t.get("pnl", 0) > 0)
        losing_trades = sum(1 for t in self.trade_log if t["action"] == "SELL" and t.get("pnl", 0) <= 0)
        total_closed = winning_trades + losing_trades

        return {
            "code": code,
            "name": info["name"],
            "period": f"{bars[0].date} ~ {bars[-1].date}",
            "days": len(bars),
            "params_type": "upgraded" if self.params.get("dynamic_spacing") else "baseline",
            "initial_capital": self.initial_capital,
            "final_equity": round(final_equity, 2),
            "total_return_pct": round(total_return * 100, 2),
            "annual_return_pct": round(annual_return * 100, 2),
            "max_drawdown_pct": round(self.state.max_drawdown_pct * 100, 2),
            "total_trades": self.state.total_trades,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "win_rate_pct": round(winning_trades / total_closed * 100, 2) if total_closed > 0 else 0,
            "realized_pnl": round(self.state.realized_pnl, 2),
            "total_transaction_cost": round(self.state.total_trades * INITIAL_CAPITAL * 0.001 * 0.5, 2),
            "avg_hold_days": 0,  # 待计算
            "trade_log": self.trade_log,
            "daily_equity": self.daily_equity,
        }

    def run_ab(self, code: str, **kwargs) -> dict:
        """运行A/B对比"""
        # A组：基准
        self.params = {**BASELINE_PARAMS}
        result_a = self.run(code, **kwargs)

        # B组：升级
        self.params = {**UPGRADED_PARAMS}
        result_b = self.run(code, **kwargs)

        return {
            "code": code,
            "baseline": result_a,
            "upgraded": result_b,
            "diff_return_pct": round(
                result_b.get("total_return_pct", 0) - result_a.get("total_return_pct", 0), 2
            ),
            "diff_drawdown_pct": round(
                result_b.get("max_drawdown_pct", 0) - result_a.get("max_drawdown_pct", 0), 2
            ),
        }


def print_result(r: dict):
    """打印单次回测结果"""
    print(f"\n{'='*60}")
    print(f"  {r.get('name', r.get('code',''))} ({r['code']}) — {r.get('params_type','')}")
    print(f"{'='*60}")
    print(f"  周期: {r.get('period','')}  |  交易日: {r.get('days','')}")
    print(f"  初始资金: ¥{r['initial_capital']:,.0f}")
    print(f"  最终权益: ¥{r['final_equity']:,.2f}")
    print(f"  总收益率: {r['total_return_pct']:+.2f}%")
    print(f"  年化收益: {r['annual_return_pct']:+.2f}%")
    print(f"  最大回撤: {r['max_drawdown_pct']:+.2f}%")
    print(f"  总交易: {r['total_trades']}笔  |  胜率: {r['win_rate_pct']:.1f}%")
    print(f"  实现盈亏: ¥{r['realized_pnl']:+,.2f}")


def print_ab(ab: dict):
    """打印A/B对比结果"""
    a = ab["baseline"]
    b = ab["upgraded"]
    print(f"\n{'='*60}")
    print(f"  {ab['code']} — A/B对比")
    print(f"{'='*60}")
    print(f"  {'指标':<16} {'A组(基准)':<16} {'B组(升级)':<16} {'差值':<12}")
    print(f"  {'─'*16} {'─'*16} {'─'*16} {'─'*12}")
    print(f"  {'总收益率':<16} {a['total_return_pct']:>+14.2f}% {b['total_return_pct']:>+14.2f}% {ab['diff_return_pct']:>+10.2f}%")
    print(f"  {'年化收益':<16} {a['annual_return_pct']:>+14.2f}% {b['annual_return_pct']:>+14.2f}% {'—':>12}")
    print(f"  {'最大回撤':<16} {a['max_drawdown_pct']:>+14.2f}% {b['max_drawdown_pct']:>+14.2f}% {ab['diff_drawdown_pct']:>+10.2f}%")
    print(f"  {'总交易笔数':<16} {a['total_trades']:>14} {b['total_trades']:>14} {'—':>12}")
    print(f"  {'胜率':<16} {a['win_rate_pct']:>13.1f}% {b['win_rate_pct']:>13.1f}% {'—':>12}")
    print(f"  {'实现盈亏':<16} Y{a['realized_pnl']:>+13,.2f} Y{b['realized_pnl']:>+13,.2f} {'--':>12}")
    print()

    # 判断
    print("  结论:")
    checks = []
    if b["total_return_pct"] >= a["total_return_pct"]:
        checks.append(f"  [OK] B组收益 {b['total_return_pct']:+.2f}% >= A组 {a['total_return_pct']:+.2f}%")
    else:
        checks.append(f"  [XX] B组收益 {b['total_return_pct']:+.2f}% < A组 {a['total_return_pct']:+.2f}%")
    if b["max_drawdown_pct"] >= a["max_drawdown_pct"]:
        checks.append(f"  [OK] B组回撤 {b['max_drawdown_pct']:+.2f}% <= A组 {a['max_drawdown_pct']:+.2f}%（绝对值比较）")
    else:
        checks.append(f"  [XX] B组回撤 {b['max_drawdown_pct']:+.2f}% > A组 {a['max_drawdown_pct']:+.2f}%")
    for c in checks:
        print(c)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Promise短仓网格回测引擎 v4.3")
    parser.add_argument("--code", type=str, default="sh510050", help="ETF代码")
    parser.add_argument("--ab", action="store_true", help="A/B对比模式")
    parser.add_argument("--all", action="store_true", help="跑全部候选标的")
    parser.add_argument("--start", type=str, default="2006-01-01", help="起始日期")
    parser.add_argument("--end", type=str, default="2026-05-22", help="结束日期")
    parser.add_argument("--output", type=str, default="", help="输出JSON文件路径")
    parser.add_argument("--verbose", action="store_true", help="详细输出交易日志")
    args = parser.parse_args()

    codes = list(SHORT_CANDIDATES.keys()) if args.all else [args.code]
    results = []

    for code in codes:
        try:
            if args.ab:
                engine = GridBacktest({})
                ab = engine.run_ab(code, start_date=args.start, end_date=args.end)
                print_ab(ab)
                results.append(ab)
            else:
                engine = GridBacktest({**UPGRADED_PARAMS})
                r = engine.run(code, start_date=args.start, end_date=args.end)
                print_result(r)
                results.append(r)
        except FileNotFoundError as e:
            print(f"  [!] {code}: 数据文件不存在，跳过 — {e}")
        except Exception as e:
            print(f"  ✗ {code}: 回测失败 — {e}")
            import traceback
            traceback.print_exc()

    # 汇总
    if len(results) > 1 and args.ab:
        print(f"\n{'='*60}")
        print(f"  全部标的 A/B 汇总")
        print(f"{'='*60}")
        total_diff = sum(r.get("diff_return_pct", 0) for r in results)
        avg_diff = total_diff / len(results)
        print(f"  标的数: {len(results)}")
        print(f"  平均收益差(B-A): {avg_diff:+.2f}%")
        better_count = sum(1 for r in results if r.get("diff_return_pct", 0) > 0)
        print(f"  B组优于A组: {better_count}/{len(results)}")

    # 输出JSON
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2, default=str)
        print(f"\n结果已保存到 {args.output}")


if __name__ == "__main__":
    main()
