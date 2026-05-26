#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick check: benchmark data structure and quadrant bug"""
import json

DATA_DIR = "D:/project/A股投资/回测数据/v4.0"

# Check 2019 benchmark data
with open(f"{DATA_DIR}/year_2019.json", 'r', encoding='utf-8') as f:
    d2019 = json.load(f)

# Benchmark fields
bm = d2019.get("benchmark", [])
print("=== Benchmark bar sample (first 3) ===")
for b in bm[:3]:
    print(f"  keys: {list(b.keys())}")
    for k, v in b.items():
        print(f"    {k}: {v}")
    break

print(f"\n  Total benchmark bars: {len(bm)}")
print(f"  Has volume? {all('volume' in b for b in bm[:10])}")
print(f"  Has ma60? {all('ma60' in b for b in bm[:10])}")
print(f"  Has pe? {all('pe' in b for b in bm[:10])}")

# Check if sh000300 exists in etfs
etf_codes = list(d2019.get("etfs", {}).keys())
print(f"\n=== ETF codes in data ({len(etf_codes)} total) ===")
print(f"  First 20: {etf_codes[:20]}")
has_300 = [c for c in etf_codes if '000300' in c or '300' in c]
print(f"  CSI300 related: {has_300}")

# Check a specific ETF's bar structure
if etf_codes:
    first_etf = etf_codes[0]
    bars = d2019["etfs"][first_etf]
    print(f"\n=== Sample ETF bar ({first_etf}): ===")
    print(f"  keys: {list(bars[0].keys())}")
    # Find July 2019
    jul_bars = [b for b in bars if b["date"].startswith("2019-07")]
    if jul_bars:
        print(f"  July 2019 bar: {jul_bars[0]}")

# Check what backtest engine actually uses for hs300
# The engine loads from data["etfs"] which contains ETF bars with MA/volume/PE
# But for quadrant: hs300 = data["benchmark"] which has no MA/volume/PE
print(f"\n=== CRITICAL CHECK: benchmark vs etf data quality ===")
bm_sample = bm[100] if len(bm) > 100 else bm[-1]
print(f"  Benchmark bar: volume={bm_sample.get('volume')}, ma60={bm_sample.get('ma60')}, pe={bm_sample.get('pe')}")

# Check if benchmark bars have the same fields as ETF bars
first_code = etf_codes[0] if etf_codes else None
if first_code:
    etf_sample = d2019["etfs"][first_code][100] if len(d2019["etfs"][first_code]) > 100 else d2019["etfs"][first_code][-1]
    print(f"  ETF bar ({first_code}): volume={etf_sample.get('volume')}, ma60={etf_sample.get('ma60')}, pe={etf_sample.get('pe')}")

# Check if 沪深300 ETF (510300) exists in data and has proper MA/PE
if "510300" in d2019.get("etfs", {}):
    hs300etf = d2019["etfs"]["510300"]
    print(f"\n  510300 ETF has {len(hs300etf)} bars")
    july = [b for b in hs300etf if b["date"].startswith("2019-07")][:5]
    for b in july:
        print(f"    {b['date']}: close={b['close']}, ma60={b.get('ma60')}, pe={b.get('pe')}")

print("\nDone!")
