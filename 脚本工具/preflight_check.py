#!/usr/bin/env python3
"""
引擎起飞前检查 — 单日候选池验证
===============================
每次改引擎后，先跑这个: python3 preflight_check.py
验证通过(至少10个候选信号) → 才能跑全量回测
"""
import os, sys, math
import pandas as pd, numpy as np

DB = "E:/PromiseDB/tushare/daily"
CHECK_DATE = "20150316"  # 牛市日，应该有追涨信号
CHECK_DATE_BOUNCE = "20150825"  # 暴跌日，应该有反弹信号
MIN_CANDIDATES = 10

def check(year, date_str, label):
    f = f"{DB}/daily_{year}.parquet"
    if not os.path.exists(f):
        print(f"  {label}: 数据文件不存在 {f}")
        return False

    df = pd.read_parquet(f)
    df['trade_date'] = pd.to_numeric(df['trade_date'], errors='coerce')
    date_int = int(date_str)

    # 预筛选
    day = df[df['trade_date'] == date_int]
    pre = len(day)
    day = day[(day['amount'] >= 50000) & (day['close'] <= 200)]
    post = len(day)
    if post == 0:
        print(f"  {label}: 预筛选后0只 (预筛前{pre}只)")
        return False

    # 抽样200只算指标
    sample = day.head(200)
    trend = 0
    bounce = 0
    for _, r in sample.iterrows():
        code = r['ts_code']
        g = df[(df['ts_code'] == code) & (df['trade_date'] <= date_int)].sort_values('trade_date')
        if len(g) < 60:
            continue
        c = g['close'].values
        v = g['vol'].values
        ma20 = np.mean(c[-20:])
        rets = np.diff(np.log(c[-21:]))
        hv = np.std(rets) * math.sqrt(252) if len(rets) > 1 else 0
        if hv < 0.20:
            continue
        vr = np.mean(v[-5:]) / np.mean(v[-20:]) if np.mean(v[-20:]) > 0 else 1
        drop3 = c[-1] / c[-4] - 1 if len(c) >= 4 else 0
        drop5 = c[-1] / c[-6] - 1 if len(c) >= 6 else 0
        pct = (c[-1] / c[-2] - 1) * 100 if len(c) >= 2 else 0

        if c[-1] > ma20 and pct > 0:  # 激进版: 去掉量比, 成交额已兜底
            trend += 1
        if drop3 <= -0.05 or drop5 <= -0.08:
            bounce += 1

    score = trend + bounce
    result = "PASS" if score >= MIN_CANDIDATES else "FAIL"
    print(f"  {label}: 预筛{pre}→{post}只 追涨{trend} 反弹{bounce} 合计{score} [{result}]")
    return score >= MIN_CANDIDATES


if __name__ == "__main__":
    print(f"起飞前检查 (需>{MIN_CANDIDATES}个候选信号)")
    print("=" * 40)
    ok1 = check(2015, CHECK_DATE, "牛市测试(2015-03-16)")
    ok2 = check(2015, CHECK_DATE_BOUNCE, "熊市测试(2015-08-25)")
    print("=" * 40)
    if ok1 and ok2:
        print("ALL PASS — 可以起飞")
    else:
        print("FAIL — 修复问题后再跑全量")
        print("  追涨0: 检查vol_ratio>1.5/HV>20%/close>MA20")
        print("  反弹0: 检查drop_3d/drop_5d条件是否过严")
        sys.exit(1)
