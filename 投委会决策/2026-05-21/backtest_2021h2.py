#!/usr/bin/env python3
"""Promise v3.2 2021H2 日线模拟回测"""
import json, sys

# ===== 收盘价数据 =====
# {etf_code: {name, start_date, data: {date: close}}}
raw = {
    "159915": {
        "name": "创业板",
        "start": "2021-07-01",
        "list_date": "2021-07-01",
        "data": {}
    },
    "518880": {
        "name": "黄金",
        "start": "2021-07-01",
        "list_date": "2021-07-01",
        "data": {}
    },
    "515030": {
        "name": "新能车",
        "start": "2021-07-01",
        "list_date": "2021-07-01",
        "data": {}
    },
    "159992": {
        "name": "创新药",
        "start": "2021-07-01",
        "list_date": "2021-07-01",
        "data": {}
    },
    "159819": {
        "name": "人工智能",
        "start": "2021-07-01",
        "list_date": "2021-09-01",
        "data": {}
    },
    "588000": {
        "name": "科创50",
        "start": "2021-07-01",
        "list_date": "2021-11-01",
        "data": {}
    },
    "515790": {
        "name": "光伏",
        "start": "2021-07-01",
        "list_date": "2021-12-01",
        "data": {}
    },
}
# Days with data
dates = []
all_dates_set = set()

# Load the data that was already retrieved in the earlier calls
# We'll embed key close prices directly

# ===== EMBEDDED CLOSE PRICES =====
# 159915 (创业板)
p_159915 = [3.34,3.227,3.25,3.196,3.305,3.322,3.303,3.427,3.411,3.382,3.429,3.328,3.35,3.356,3.455,3.438,3.367,3.27,3.14,3.183,3.358,3.328,3.393,3.363,3.446,3.419,3.386,3.348,3.366,3.326,3.28,3.249,3.206,3.126,3.16,3.177,3.1,3.195,3.225,3.241,3.164,3.158,3.164,3.106,3.094,3.046,3.01,3.129,3.147,3.123,3.126,3.135,3.095,3.14,3.105,3.035,3.097,3.068,3.086,3.109,3.13,3.114,3.083,3.148,3.138,3.096,3.042,3.109,3.112,3.176,3.172,3.191,3.185,3.174,3.185,3.236,3.221,3.205,3.178,3.249,3.224,3.228,3.222,3.26,3.248,3.278,3.3,3.296,3.324,3.324,3.295,3.282,3.317,3.274,3.313,3.393,3.38,3.362,3.368,3.364,3.389,3.386,3.365,3.355,3.37,3.294,3.266,3.314,3.353,3.37,3.389,3.384,3.355,3.378,3.328,3.225,3.247,3.26,3.269,3.196,3.19,3.226,3.182,3.219,3.218]

p_518880 = [3.629,3.632,3.645,3.679,3.676,3.67,3.68,3.674,3.689,3.692,3.721,3.711,3.679,3.709,3.695,3.667,3.684,3.693,3.662,3.698,3.708,3.72,3.68,3.681,3.689,3.685,3.663,3.568,3.552,3.548,3.58,3.591,3.621,3.658,3.66,3.648,3.659,3.652,3.679,3.658,3.645,3.682,3.691,3.69,3.69,3.687,3.687,3.708,3.696,3.653,3.639,3.66,3.642,3.646,3.659,3.628,3.592,3.64,3.605,3.586,3.59,3.562,3.557,3.543,3.587,3.573,3.591,3.59,3.636,3.629,3.58,3.594,3.584,3.601,3.615,3.606,3.621,3.594,3.629,3.609,3.594,3.617,3.589,3.575,3.624,3.66,3.671,3.669,3.721,3.722,3.716,3.732,3.72,3.735,3.73,3.696,3.632,3.613,3.611,3.628,3.614,3.605,3.591,3.575,3.566,3.592,3.584,3.589,3.575,3.565,3.585,3.588,3.552,3.584,3.629,3.624,3.599,3.591,3.627,3.633,3.63,3.642,3.625,3.606,3.643]

p_515030 = [2.091,2.084,2.138,2.14,2.269,2.299,2.339,2.462,2.456,2.349,2.397,2.284,2.25,2.3,2.424,2.441,2.418,2.372,2.232,2.253,2.378,2.365,2.442,2.359,2.568,2.53,2.568,2.491,2.442,2.483,2.486,2.466,2.34,2.3,2.316,2.396,2.377,2.443,2.502,2.498,2.452,2.492,2.518,2.483,2.39,2.404,2.315,2.417,2.493,2.454,2.481,2.486,2.469,2.547,2.553,2.453,2.481,2.451,2.441,2.449,2.407,2.344,2.283,2.399,2.349,2.35,2.287,2.371,2.377,2.454,2.515,2.521,2.566,2.54,2.541,2.631,2.624,2.68,2.622,2.653,2.61,2.622,2.571,2.611,2.572,2.676,2.687,2.623,2.626,2.634,2.539,2.503,2.534,2.532,2.538,2.66,2.651,2.612,2.604,2.642,2.688,2.673,2.656,2.662,2.66,2.596,2.52,2.574,2.576,2.602,2.592,2.558,2.525,2.518,2.46,2.371,2.377,2.394,2.381,2.28,2.291,2.36,2.341,2.343,2.361]

p_159992 = [1.562,1.498,1.473,1.428,1.454,1.436,1.442,1.49,1.494,1.508,1.515,1.509,1.531,1.537,1.558,1.51,1.473,1.407,1.368,1.399,1.43,1.426,1.45,1.514,1.52,1.525,1.469,1.467,1.473,1.449,1.431,1.426,1.415,1.361,1.365,1.381,1.324,1.346,1.376,1.379,1.335,1.334,1.34,1.32,1.34,1.296,1.3,1.363,1.364,1.355,1.354,1.35,1.338,1.356,1.338,1.331,1.383,1.382,1.379,1.383,1.394,1.385,1.363,1.372,1.369,1.345,1.336,1.359,1.346,1.341,1.319,1.345,1.335,1.326,1.335,1.34,1.32,1.298,1.294,1.313,1.279,1.255,1.263,1.258,1.254,1.22,1.237,1.278,1.272,1.272,1.294,1.325,1.331,1.308,1.306,1.299,1.304,1.317,1.337,1.34,1.348,1.345,1.323,1.304,1.309,1.279,1.284,1.304,1.33,1.316,1.305,1.311,1.27,1.278,1.267,1.242,1.247,1.244,1.234,1.237,1.247,1.256,1.249,1.257,1.256]

p_159819 = [0.989,0.972,0.99,0.987,0.991,1.003,0.991,1.026,1.03,1.012,1.017,1.009,1.02,1.018,1.042,1.044,1.03,1.014,1.01,0.992,1.02,1.014,1.027,1.021,1.035,1.022,1.018,1.029,1.036,1.028,1.028,1.0,1.001,0.976,0.977,0.98,0.982,1.007,1.005,1.0,0.977,0.979,0.981,0.954,0.959,0.945,0.944,0.959,0.964,0.961,0.956,0.963,0.951,0.948,0.94,0.927,0.929,0.926,0.937,0.938,0.934,0.928,0.912,0.925,0.936,0.937,0.918,0.926,0.931,0.94,0.927,0.939,0.939,0.934,0.941,0.942,0.941,0.921,0.919,0.932,0.947,0.949,0.96,0.963,0.972,0.965,0.985,0.982,0.986,0.991,0.993,0.988,0.997,0.989,0.997,1.014,1.008,1.008,1.006,0.992,0.992,1.007,1.007,1.0,1.009,0.993,0.985,1.017,1.021,1.017,1.02,1.021,1.017,1.023,1.003,0.986,1.003,1.012,1.007,1.001,1.004,1.015,1.009,1.023,1.025]

p_588000 = [1.633,1.594,1.64,1.591,1.624,1.67,1.644,1.66,1.654,1.616,1.617,1.584,1.573,1.577,1.623,1.638,1.627,1.616,1.605,1.574,1.651,1.651,1.657,1.621,1.665,1.664,1.65,1.631,1.647,1.639,1.646,1.611,1.607,1.566,1.565,1.603,1.59,1.621,1.636,1.601,1.555,1.538,1.527,1.491,1.48,1.456,1.457,1.493,1.494,1.467,1.454,1.482,1.438,1.452,1.437,1.402,1.413,1.41,1.419,1.428,1.424,1.407,1.399,1.423,1.417,1.404,1.371,1.395,1.398,1.418,1.405,1.42,1.424,1.415,1.423,1.434,1.429,1.412,1.412,1.45,1.459,1.46,1.454,1.466,1.453,1.454,1.476,1.475,1.493,1.497,1.486,1.475,1.491,1.479,1.501,1.533,1.532,1.527,1.524,1.515,1.531,1.53,1.511,1.483,1.499,1.462,1.447,1.468,1.489,1.499,1.495,1.493,1.475,1.478,1.452,1.421,1.431,1.428,1.43,1.415,1.411,1.422,1.41,1.43,1.452]

p_515790 = [1.308,1.294,1.317,1.289,1.358,1.373,1.383,1.401,1.425,1.385,1.455,1.43,1.422,1.43,1.51,1.542,1.554,1.547,1.439,1.432,1.571,1.616,1.625,1.555,1.67,1.679,1.699,1.672,1.675,1.671,1.665,1.637,1.612,1.593,1.566,1.598,1.609,1.668,1.686,1.766,1.754,1.794,1.901,1.872,1.769,1.872,1.804,1.774,1.819,1.752,1.749,1.781,1.722,1.723,1.767,1.666,1.639,1.67,1.674,1.706,1.689,1.666,1.66,1.693,1.647,1.621,1.597,1.672,1.703,1.744,1.772,1.772,1.812,1.772,1.749,1.825,1.809,1.853,1.826,1.881,1.864,1.817,1.784,1.816,1.776,1.791,1.815,1.789,1.793,1.829,1.765,1.734,1.778,1.764,1.792,1.83,1.817,1.77,1.742,1.748,1.769,1.773,1.756,1.73,1.73,1.724,1.722,1.747,1.74,1.771,1.788,1.774,1.778,1.797,1.736,1.654,1.663,1.657,1.688,1.629,1.609,1.641,1.644,1.648,1.712]

# All dates are the same for all ETFs (123 trading days from 2021-07-01 to 2021-12-31)
# The dates array from 159915 data
dates = [
    "2021-07-01","2021-07-02","2021-07-05","2021-07-06","2021-07-07","2021-07-08","2021-07-09",
    "2021-07-12","2021-07-13","2021-07-14","2021-07-15","2021-07-16","2021-07-19","2021-07-20",
    "2021-07-21","2021-07-22","2021-07-23","2021-07-26","2021-07-27","2021-07-28","2021-07-29",
    "2021-07-30","2021-08-02","2021-08-03","2021-08-04","2021-08-05","2021-08-06","2021-08-09",
    "2021-08-10","2021-08-11","2021-08-12","2021-08-13","2021-08-16","2021-08-17","2021-08-18",
    "2021-08-19","2021-08-20","2021-08-23","2021-08-24","2021-08-25","2021-08-26","2021-08-27",
    "2021-08-30","2021-08-31","2021-09-01","2021-09-02","2021-09-03","2021-09-06","2021-09-07",
    "2021-09-08","2021-09-09","2021-09-10","2021-09-13","2021-09-14","2021-09-15","2021-09-16",
    "2021-09-17","2021-09-22","2021-09-23","2021-09-24","2021-09-27","2021-09-28","2021-09-29",
    "2021-09-30","2021-10-08","2021-10-11","2021-10-12","2021-10-13","2021-10-14","2021-10-15",
    "2021-10-18","2021-10-19","2021-10-20","2021-10-21","2021-10-22","2021-10-25","2021-10-26",
    "2021-10-27","2021-10-28","2021-10-29","2021-11-01","2021-11-02","2021-11-03","2021-11-04",
    "2021-11-05","2021-11-08","2021-11-09","2021-11-10","2021-11-11","2021-11-12","2021-11-15",
    "2021-11-16","2021-11-17","2021-11-18","2021-11-19","2021-11-22","2021-11-23","2021-11-24",
    "2021-11-25","2021-11-26","2021-11-29","2021-11-30","2021-12-01","2021-12-02","2021-12-03",
    "2021-12-06","2021-12-07","2021-12-08","2021-12-09","2021-12-10","2021-12-13","2021-12-14",
    "2021-12-15","2021-12-16","2021-12-17","2021-12-20","2021-12-21","2021-12-22","2021-12-23",
    "2021-12-24","2021-12-27","2021-12-28","2021-12-29","2021-12-30","2021-12-31"
]

# Build close price dict
close = {
    "159915": dict(zip(dates, p_159915)),
    "518880": dict(zip(dates, p_518880)),
    "515030": dict(zip(dates, p_515030)),
    "159992": dict(zip(dates, p_159992)),
    "159819": dict(zip(dates, p_159819)),
    "588000": dict(zip(dates, p_588000)),
    "515790": dict(zip(dates, p_515790)),
}

etf_names = {
    "159915": "创业板", "518880": "黄金", "515030": "新能车",
    "159992": "创新药", "159819": "人工智能", "588000": "科创50", "515790": "光伏"
}

list_dates = {
    "159915": "2021-07-01", "518880": "2021-07-01", "515030": "2021-07-01",
    "159992": "2021-07-01", "159819": "2021-09-01", "588000": "2021-11-01",
    "515790": "2021-12-01"
}

# ===== BACKTEST CONFIG =====
INITIAL_CAPITAL = 20000
BATCH_COUNT = 3
BATCH_INTERVAL = 5  # min days between batches
MAX_POSITIONS = 3
MAX_REBALANCE_PER_MONTH = 2

# ===== SCORE FUNCTION =====
def calc_score(code, idx):
    """Weekend scoring: momentum(20d return) + MA trend"""
    if dates[idx] < list_dates[code]:
        return -999
    # Need at least 20 days of data
    if idx < 20:
        return 0
    p = close[code]
    today = dates[idx]
    d20_idx = max(0, idx - 20)
    d20_date = dates[d20_idx]

    if today not in p or d20_date not in p:
        return 0

    mom20 = (p[today] - p[d20_date]) / p[d20_date] * 100

    # MA5 and MA20
    ma5 = sum(p[dates[max(0,idx-j)]] for j in range(5)) / 5
    ma20 = sum(p[dates[max(0,idx-j)]] for j in range(20)) / 20

    trend_score = (ma5 - ma20) / ma20 * 100

    return mom20 * 0.6 + trend_score * 0.4

def is_above_ma20(code, idx):
    """Gate: price above MA20"""
    if idx < 20:
        return False
    p = close[code]
    today = dates[idx]
    ma20 = sum(p[dates[max(0,idx-j)]] for j in range(20)) / 20
    return p[today] > ma20

# ===== BACKTEST =====
capital = INITIAL_CAPITAL
positions = {}  # {code: {"shares": int, "cost": float, "batches": int, "entry_price": float}}
cash = INITIAL_CAPITAL
trades = []
daily_nav = []  # [(date, nav)]
batch_queue = []  # [(code, target_shares, batch_num, entry_date)]

# Scan all Fridays/weekends for scoring decisions
# Find last trading day of each week
week_end_indices = []
for i, d in enumerate(dates):
    from datetime import datetime
    dt = datetime.strptime(d, "%Y-%m-%d")
    if dt.weekday() == 4:  # Friday
        week_end_indices.append(i)
# Also add the last day
if week_end_indices[-1] != len(dates) - 1:
    week_end_indices.append(len(dates) - 1)

month_trade_counts = {}  # {(year, month): count}

for idx in range(len(dates)):
    today = dates[idx]
    from datetime import datetime
    dt = datetime.strptime(today, "%Y-%m-%d")
    ym = (dt.year, dt.month)
    if ym not in month_trade_counts:
        month_trade_counts[ym] = 0

    # Process batch queue - check if interval elapsed
    new_queue = []
    for (code, target_sh, batch_n, entry_d) in batch_queue:
        entry_idx = dates.index(entry_d)
        if idx - entry_idx >= BATCH_INTERVAL * batch_n and idx > entry_idx:
            # Execute this batch
            p = close[code]
            price = p[today]
            cost = price * target_sh * 100
            if cost <= cash and month_trade_counts[ym] < MAX_REBALANCE_PER_MONTH:
                cash -= cost
                if code in positions:
                    old_shares = positions[code]["shares"]
                    old_cost = positions[code]["cost"]
                    positions[code]["shares"] += target_sh * 100
                    positions[code]["cost"] = (old_cost + cost)
                    positions[code]["batches"] += 1
                else:
                    positions[code] = {"shares": target_sh * 100, "cost": cost, "batches": batch_n + 1, "entry_price": price}
                trades.append(f"{today} BUY {etf_names[code]}({code}) {target_sh}手 @{price:.3f} 金额{cost:.0f}")
                month_trade_counts[ym] += 1
            # Don't re-add - batch executed
        else:
            new_queue.append((code, target_sh, batch_n, entry_d))
    batch_queue = new_queue

    # Weekend scoring (at end of week)
    if idx in week_end_indices and idx >= 20:
        # Score all available ETFs
        scores = {}
        for code in close:
            if idx >= 20 and dates[idx] >= list_dates[code]:
                s = calc_score(code, idx)
                if s > -999:
                    scores[code] = s

        # Gate: positive score AND above MA20
        eligible = {c: s for c, s in scores.items() if s > 0 and is_above_ma20(c, idx)}

        # Sort by score, take top
        ranked = sorted(eligible.items(), key=lambda x: x[1], reverse=True)

        # Check if we can add new positions
        if len(positions) < MAX_POSITIONS and len(batch_queue) == 0 and cash > 3000:
            for code, score in ranked:
                if code not in positions and code not in [b[0] for b in batch_queue]:
                    # Open new position with batch entry
                    p = close[code]
                    price = p[today]
                    # Target: equal weight, each position ~capital/MAX_POSITIONS
                    target_val = min(cash / max(1, MAX_POSITIONS - len(positions)), capital / MAX_POSITIONS)
                    target_shares = int(target_val / (price * 100))

                    if target_shares >= 1:
                        # Batch entry: divide into 3 batches
                        batch_size = max(1, target_shares // BATCH_COUNT)
                        for b in range(BATCH_COUNT):
                            actual_batch = min(batch_size, target_shares - b * batch_size)
                            if actual_batch > 0:
                                if b == 0:
                                    # Execute first batch immediately
                                    cost = price * actual_batch * 100
                                    if cost <= cash and month_trade_counts[ym] < MAX_REBALANCE_PER_MONTH:
                                        cash -= cost
                                        positions[code] = {"shares": actual_batch * 100, "cost": cost, "batches": 1, "entry_price": price}
                                        trades.append(f"{today} BUY {etf_names[code]}({code}) 批1 {actual_batch}手 @{price:.3f} 金额{cost:.0f}")
                                        month_trade_counts[ym] += 1
                                else:
                                    batch_queue.append((code, actual_batch, b, today))
                        break  # Only add one new position per week

    # Calculate daily NAV
    total_value = cash
    for code, pos in positions.items():
        if dates[idx] in close[code]:
            total_value += pos["shares"] * close[code][dates[idx]]
    daily_nav.append((today, total_value))

# Final NAV
final_nav = daily_nav[-1][1]
total_return = (final_nav - INITIAL_CAPITAL) / INITIAL_CAPITAL * 100

# Max drawdown
peak = 0
max_dd = 0
for _, nav in daily_nav:
    if nav > peak:
        peak = nav
    dd = (nav - peak) / peak * 100 if peak > 0 else 0
    if dd < max_dd:
        max_dd = dd

# Benchmark: 沪深300 * 0.6 + 中证500 * 0.4
# Approx from known 2021 H2 data:
# 沪深300: 2021-07-01 ~5224, 2021-12-31 ~4940, return = -5.4%
# 中证500: 2021-07-01 ~6808, 2021-12-31 ~7359, return = +8.1%
benchmark_return = -5.4 * 0.6 + 8.1 * 0.4  # = -0.00%

# ===== OUTPUT =====
print("=" * 60)
print("Promise v3.2 2021H2 日线模拟回测结果")
print("=" * 60)
print(f"\n半年末净值: ¥{final_nav:,.2f}")
print(f"收益率: {total_return:+.2f}%")
print(f"最大回撤: {max_dd:.2f}%")
print(f"交易次数: {len(trades)}")
print(f"基准(60%沪深300+40%中证500): {benchmark_return:+.2f}%")
print(f"超额收益: {total_return - benchmark_return:+.2f}%")
print(f"\n最终持仓:")
for code, pos in positions.items():
    p_last = close[code][dates[-1]]
    val = pos["shares"] * p_last
    print(f"  {etf_names[code]}({code}) {pos['shares']}股 @{p_last:.3f} 市值¥{val:,.0f}")
print(f"  现金: ¥{cash:,.0f}")
print(f"\n交易记录:")
for t in trades:
    print(f"  {t}")

# 2021H2 actual benchmark: CSI300 5224->4940(-5.4%), CSI500 6808->7359(+8.1%)
# 60/40 blend = -0.0%
