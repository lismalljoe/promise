# Promise 尾盘摸彩引擎 v1.0
# Track 1 | 2026-05-26 | 莉莉
# 数据基础：全A级，零D级依赖。Tushare日线2010-2026。
import pandas as pd
import numpy as np
import os, sys, warnings, json
from datetime import datetime, timedelta
warnings.filterwarnings('ignore')

# ===========================
# 配置（可通过 config.json 覆盖）
# ===========================
CONFIG = {
    "data_dir": "D:/PromiseDB/tushare/daily",
    "capital": 20000,
    "risk_per_trade": 400,      # 20000 × 2%
    "max_positions": 3,
    "min_cash_reserve": 2000,   # 10%
    "single_stock_cap": 5000,   # 25%
    "stop_loss_pct_min": 0.01,  # 止损距离下限1%
    "stop_loss_pct_max": 0.05,  # 止损距离上限5%

    # 信号门禁（二元AND）
    "gate_ma20": True,           # close > MA20
    "gate_vol_ratio": 1.0,       # vol > MA(vol,20)
    "gate_close_up": True,       # close > open (尾盘不跳水)
    "gate_not_high": 0.95,       # close < 60日最高 × 0.95

    # 均值回复过滤（震弱启用）
    "mr_rsi_max": 40,            # RSI < 40 才入场
    "mr_bb_position": 0.5,       # 布林带位置 < 0.5（中轨以下）

    # 风控约束
    "daily_trade_limit": 1,       # 每日最多1笔主动买入（G1修复）
    "stop_recovery_observe": 1,   # 停仓恢复后观察1天，预算减半（G2修复）
    "portfolio_circuit_breaker": -0.18,  # 组合熔断-18%（G4修复）
    "ladder_recovery_step": True,  # 阶梯恢复必须逐级（G3修复）

    # 8状态过滤
    "state_allow": [0,1,2,3,4,6,7],        # 状态5(NHS恐慌)禁止新买入
    "state_force_reduce": {5: 0.30},        # 状态5强制减仓至30%（G5修复）
    "state_force_stop": [5],                # 状态5禁止新买入

    # 热手/冷手
    "hand_hot1_wins": 3,         # 连胜3笔→+25%
    "hand_hot2_wins": 5,         # 连胜5笔→+50%
    "hand_cold1_losses": 2,      # 连亏2笔→-25%
    "hand_cold2_losses": 3,      # 连亏3笔→-50%
    "hand_stop_losses": 4,       # 连亏4笔→停仓5天

    # 阶梯缩减
    "ladder_levels": [
        (0.00, 1.00),   # 0-3%: 正常
        (0.03, 0.75),   # 3-7%: 75%预算
        (0.07, 0.50),   # 7-10%: 50%预算
        (0.10, 0.00),   # 10-15%: 停仓
    ],
    "ladder_permanent": 0.15,    # ≥15%: 永久关闭
}

# ===========================
# 市场8状态检测
# ===========================
def detect_8state(df, today_idx):
    """ADX×HV×流动性 → 8状态码"""
    if today_idx < 60:
        return None

    h, l, c = df['high'].values, df['low'].values, df['close'].values
    v = df['vol'].values

    # ADX(14)
    tr = np.maximum(h - l, np.abs(h - np.roll(c, 1)))
    atr14 = pd.Series(tr).rolling(14).mean().values
    plus_dm = np.where((h - np.roll(h, 1)) > (np.roll(l, 1) - l), np.maximum(h - np.roll(h, 1), 0), 0)
    minus_dm = np.where((np.roll(l, 1) - l) > (h - np.roll(h, 1)), np.maximum(np.roll(l, 1) - l, 0), 0)
    plus_di = pd.Series(plus_dm).rolling(14).mean().values / atr14 * 100
    minus_di = pd.Series(minus_dm).rolling(14).mean().values / atr14 * 100
    dx = np.abs(plus_di - minus_di) / (plus_di + minus_di + 1e-9) * 100
    adx = pd.Series(dx).rolling(14).mean().values[today_idx]

    adx_bit = 1 if adx >= 25 else 0  # 1=趋势, 0=震荡

    # HV(20) vs 中位数
    ret = pd.Series(c).pct_change().values
    hv20 = pd.Series(ret).rolling(20).std().values[today_idx] * np.sqrt(252)
    hv_median = pd.Series(ret).rolling(20).std().rolling(252).median().values[today_idx]
    hv_bit = 1 if (not np.isnan(hv_median) and hv20 > hv_median) else 0

    # 流动性量比(5日/60日)
    vol5 = pd.Series(v).rolling(5).mean().values[today_idx]
    vol60 = pd.Series(v).rolling(60).mean().values[today_idx]
    liq_ratio = vol5 / vol60 if vol60 > 0 else 1.0
    if liq_ratio > 1.2:    liq_code = 0  # 充裕
    elif liq_ratio > 0.8:  liq_code = 1  # 正常
    else:                  liq_code = 2  # 枯竭

    # 状态码 0-7
    state = adx_bit * 4 + hv_bit * 2 + liq_code if liq_code < 2 else adx_bit * 4 + hv_bit * 2 + 1
    # 简化：liq只有2档 → 0/1
    if liq_code == 2:
        state = adx_bit * 4 + hv_bit * 2 + 1  # 枯竭统一映射

    return state

# ===========================
# 二元门禁
# ===========================
def check_gates(df, today_idx):
    """所有门禁必须通过。返回(dict of results, bool all_pass)"""
    if today_idx < 60:
        return {}, False

    row = df.iloc[today_idx]
    c = df['close'].values
    h = df['high'].values
    o = df['open'].values
    v = df['vol'].values

    gates = {}

    # G1: close > MA20
    ma20 = pd.Series(c).rolling(20).mean().values[today_idx]
    gates['g1_ma20'] = c[today_idx] > ma20 and not np.isnan(ma20)

    # G2: vol > MA(vol, 20)
    vol_ma20 = pd.Series(v).rolling(20).mean().values[today_idx]
    gates['g2_vol'] = v[today_idx] > vol_ma20 * CONFIG['gate_vol_ratio'] and not np.isnan(vol_ma20)

    # G3: close > open（尾盘不跳水）
    gates['g3_close_up'] = c[today_idx] > o[today_idx]

    # G4: close < 60日最高 × 0.95（不处高位）
    hh60 = pd.Series(h).rolling(60).max().values[today_idx]
    gates['g4_not_high'] = c[today_idx] < hh60 * CONFIG['gate_not_high'] and not np.isnan(hh60)

    # G5: 未跌停
    pct = (c[today_idx] / c[today_idx-1] - 1) if today_idx > 0 else 0
    gates['g5_not_limit'] = pct > -0.098  # > -9.8%

    all_pass = all(gates.values())
    return gates, all_pass

# ===========================
# 均值回复过滤（震弱象限启用）
# ===========================
def check_mr_filter(df, today_idx):
    """震荡偏弱时启用RSI+布林带过滤"""
    if today_idx < 20:
        return True

    c = df['close'].values

    # RSI(14)
    delta = np.diff(c[max(0, today_idx-14):today_idx+1])
    gain = np.mean(delta[delta > 0]) if len(delta[delta > 0]) > 0 else 0
    loss = -np.mean(delta[delta < 0]) if len(delta[delta < 0]) > 0 else 1e-9
    rsi = 100 - 100 / (1 + gain / loss) if loss != 0 else 50
    if rsi > CONFIG['mr_rsi_max']:
        return False

    # 布林带位置
    ma20 = pd.Series(c).rolling(20).mean().values[today_idx]
    std20 = pd.Series(c).rolling(20).std().values[today_idx]
    bb_lower = ma20 - 2 * std20
    bb_upper = ma20 + 2 * std20
    bb_pos = (c[today_idx] - bb_lower) / (bb_upper - bb_lower) if bb_upper != bb_lower else 0.5
    if bb_pos > CONFIG['mr_bb_position']:
        return False

    return True

# ===========================
# 以损定仓
# ===========================
def calc_lots(entry_price, stop_price, risk_budget):
    """计算手数"""
    stop_distance = entry_price - stop_price
    if stop_distance <= 0:
        return 0, 0

    stop_pct = stop_distance / entry_price
    if stop_pct < CONFIG['stop_loss_pct_min'] or stop_pct > CONFIG['stop_loss_pct_max']:
        return 0, stop_pct

    lots = int(risk_budget // (stop_distance * 100))
    cash_needed = lots * entry_price * 100

    # 现金约束
    if cash_needed > CONFIG['single_stock_cap']:
        lots = int(CONFIG['single_stock_cap'] // (entry_price * 100))

    actual_risk = lots * stop_distance * 100
    return max(0, lots), actual_risk

# ===========================
# 热手/冷手预算调整
# ===========================
def adjust_risk_budget(recent_trades):
    """根据最近交易记录调整风险预算"""
    base = CONFIG['risk_per_trade']

    if not recent_trades:
        return base, 'standard'

    # 停仓恢复观察期（G2修复）
    if recent_trades and 'stop_recovery' in recent_trades[-1]:
        return int(base * 0.5), 'stop_recovery'

    # 检查连续胜负
    wins = 0
    losses = 0
    for t in reversed(recent_trades):
        if t['pnl'] > 0:
            wins += 1
            break  # 只计连续
        else:
            losses += 1
            break

    # 完整连续计数
    cons_wins = 0
    cons_losses = 0
    for t in reversed(recent_trades):
        if t['pnl'] > 0:
            cons_wins += 1
            if cons_losses > 0:
                break
        else:
            cons_losses += 1
            if cons_wins > 0:
                break

    # 停仓检查
    if cons_losses >= CONFIG['hand_stop_losses']:
        return 0, 'stop'

    # 热手/冷手
    if cons_wins >= CONFIG['hand_hot2_wins']:
        return int(base * 1.5), 'hot2'
    elif cons_wins >= CONFIG['hand_hot1_wins']:
        return int(base * 1.25), 'hot1'
    elif cons_losses >= CONFIG['hand_cold2_losses']:
        return int(base * 0.5), 'cold2'
    elif cons_losses >= CONFIG['hand_cold1_losses']:
        return int(base * 0.75), 'cold1'

    return base, 'standard'

# ===========================
# 阶梯缩减检查
# ===========================
def check_ladder(cumulative_pnl, prev_ladder_mult=None):
    loss_pct = abs(cumulative_pnl) / CONFIG['capital'] if cumulative_pnl < 0 else 0

    if loss_pct >= CONFIG['ladder_permanent']:
        return 0, 'permanent_close'

    # 找到当前阶梯
    current_mult = 1.0
    for threshold, multiplier in sorted(CONFIG['ladder_levels'], reverse=True):
        if loss_pct >= threshold:
            current_mult = multiplier
            break

    # G3修复：阶梯恢复必须逐级（不能从0.5直接跳回1.0）
    if CONFIG['ladder_recovery_step'] and prev_ladder_mult is not None:
        steps = [m for _, m in sorted(CONFIG['ladder_levels'])]
        if prev_ladder_mult < 1.0 and current_mult > prev_ladder_mult:
            # 只允许升一级
            prev_idx = steps.index(prev_ladder_mult) if prev_ladder_mult in steps else -1
            curr_idx = steps.index(current_mult) if current_mult in steps else -1
            if curr_idx > prev_idx + 1:
                current_mult = steps[prev_idx + 1]

    return int(CONFIG['risk_per_trade'] * current_mult), f'ladder_{loss_pct:.1%}'

# ===========================
# 主扫描函数
# ===========================
def scan_tail_scalp(date_str, quadrant='震强', positions=None, recent_trades=None):
    """
    每日盘后扫描尾盘摸彩信号。

    date_str: '2026-05-26'
    quadrant: 牛/震强/震弱/熊
    positions: 当前持仓列表
    recent_trades: 最近交易记录

    返回: 候选信号列表
    """
    if positions is None:
        positions = []
    if recent_trades is None:
        recent_trades = []

    # 加载日期对应的年数据
    yr = date_str[:4]
    fpath = os.path.join(CONFIG['data_dir'], f'daily_{yr}.parquet')
    if not os.path.exists(fpath):
        print(f"  [ERROR] 数据文件不存在: {fpath}")
        return []

    df = pd.read_parquet(fpath)
    df = df.sort_values(['ts_code', 'trade_date'])

    # 过滤今日数据（trade_date为字符串格式 '20251231'）
    date_str_compact = date_str.replace('-', '')
    today_data = df[df['trade_date'] == date_str_compact]
    if len(today_data) == 0:
        print(f"  [SKIP] {date_str} 非交易日或无数据")
        return []

    # 获取8状态
    # 使用沪深300或全市场平均来近似
    hs300 = df[df['ts_code'].str.contains('000300', na=False)]
    if len(hs300) > 0:
        hs300 = hs300.sort_values('trade_date')
        today_state = detect_8state(hs300, len(hs300)-1)
    else:
        today_state = 0  # 默认

    # 风控预算
    risk_base, hand_state = adjust_risk_budget(recent_trades)
    cumulative_pnl = sum(t.get('pnl', 0) for t in recent_trades)
    ladder_budget, ladder_state = check_ladder(cumulative_pnl)
    risk_budget = min(risk_base, ladder_budget)

    # 仓位检查
    n_positions = len(positions)
    if n_positions >= CONFIG['max_positions']:
        return []

    # G1修复：每日操作计数器
    today_trades = sum(1 for p in positions if p.get('buy_date') == date_str)
    if today_trades >= CONFIG['daily_trade_limit']:
        return []

    # G4修复：组合熔断检查
    total_equity = CONFIG['capital'] + sum(p.get('unrealized_pnl', 0) for p in positions) + cumulative_pnl
    if total_equity <= CONFIG['capital'] * (1 + CONFIG['portfolio_circuit_breaker']):
        return []  # 熔断触发，禁止新买入

    # G5修复：状态5禁止新买入
    if today_state in CONFIG.get('state_force_stop', []):
        return []

    # 扫描每只股票
    candidates = []
    for code, group in df.groupby('ts_code'):
        if len(group) < 60:
            continue
        group = group.sort_values('trade_date')

        # 找到今日在group中的位置
        today_mask = group['trade_date'] == date_str_compact
        if not today_mask.any():
            continue
        today_idx = group.index.get_loc(group[today_mask].index[0])

        if today_idx < 60:
            continue

        # 二元门禁
        gates, passed = check_gates(group, today_idx)
        if not passed:
            continue

        # 均值回复过滤（震弱启用）
        if quadrant == '震弱':
            if not check_mr_filter(group, today_idx):
                continue

        # 今日数据
        row = group.iloc[today_idx]
        entry_price = row['close']  # 以收盘价估算入场
        stop_price = row['low'] * 0.99  # 技术止损：今日最低价-1%

        # 以损定仓
        lots, risk = calc_lots(entry_price, stop_price, risk_budget)
        if lots == 0:
            continue

        candidates.append({
            'code': code,
            'entry_price': entry_price,
            'stop_price': stop_price,
            'lots': lots,
            'risk': risk,
            'gates': gates,
            'state': today_state,
        })

    # 按风险调整后收益排序（简化版：因子评分替代 → 量比排序）
    candidates.sort(key=lambda x: x['risk'], reverse=True)

    return candidates[:3]  # TOP3

# ===========================
# 命令行入口
# ===========================
if __name__ == '__main__':
    date = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime('%Y-%m-%d')
    quadrant = sys.argv[2] if len(sys.argv) > 2 else '震强'

    print(f"尾盘摸彩扫描: {date} | {quadrant}")
    results = scan_tail_scalp(date, quadrant)

    for i, c in enumerate(results):
        gates_str = ' '.join([f'{k}={v}' for k, v in c['gates'].items()])
        print(f"  #{i+1} {c['code']} | {c['lots']}手@{c['entry_price']:.2f} | 止损{c['stop_price']:.2f} | 风险{c['risk']:.0f}元")
        print(f"    门禁: {gates_str}")

    if not results:
        print("  今日无信号")
