"""Quick debug: test scoring on real data"""
import json, os

data_dir = "D:/project/A股投资/回测数据/v4.0"
year = 2019

# Load data (simplified - just check raw data)
with open(f"{data_dir}/year_{year}.json", 'r', encoding='utf-8') as f:
    raw = json.load(f)

# Find a test date with enough history
test_date = "2019-05-06"  # May 2019, ~80 trading days in
etf_code = "510300"

bars = raw["etfs"].get(etf_code, [])
if not bars:
    print(f"Code {etf_code} not found. Available: {list(raw['etfs'].keys())[:10]}")
else:
    # Find bar index for test date
    idx = None
    for i, b in enumerate(bars):
        if b["date"] <= test_date:
            idx = i
    print(f"{etf_code}: total={len(bars)} bars, idx at {test_date}={idx}")

    if idx and idx >= 63:
        close_now = bars[idx]["close"]
        close_3m = bars[idx-63]["close"]
        momentum = (close_now - close_3m) / close_3m * 100
        print(f"  close_now={close_now}, close_63d_ago={close_3m}, momentum={momentum:.1f}%")

        # Compute MA values
        closes = [b["close"] for b in bars[:idx+1]]
        ma20 = sum(closes[-20:]) / 20
        ma60 = sum(closes[-60:]) / 60
        print(f"  MA20={ma20:.3f}, MA60={ma60:.3f}, close={close_now}")

        # What would score_etf compute?
        trend_raw = 0
        if close_now > ma20:
            trend_raw = 5
        if close_now > ma60:
            trend_raw = 15
        print(f"  trend_raw={trend_raw}")

        # Check bottom_score conditions
        print(f"\n  Bottom score check for LONG bin:")
        # PE分位
        print(f"  PE available: {bars[idx].get('pe', 'N/A')}")

print("\n--- Check all ETFs for April 2019 ---")
scan_date = "2019-04-01"
available = []
for code, bars in raw["etfs"].items():
    idx = None
    for i, b in enumerate(bars):
        if b["date"] <= scan_date:
            idx = i
    if idx and idx >= 63:
        close = bars[idx]["close"]
        close_63 = bars[idx-63]["close"]
        mom = (close - close_63) / close_63 * 100
        available.append((code, mom, close))
available.sort(key=lambda x: x[1], reverse=True)
print(f"ETFs with >=63 days by {scan_date}: {len(available)}")
for code, mom, close in available[:10]:
    print(f"  {code}: mom={mom:+.1f}% close={close:.3f}")
