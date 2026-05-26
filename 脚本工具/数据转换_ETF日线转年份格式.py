#!/usr/bin/env python3
"""
数据转换器：单ETF日线JSON → 引擎所需的按年打包格式
输入：数据/ETF日线/etf_{code}_daily.json（每只ETF一个文件）
输出：回测数据/v4.0/year_{YYYY}.json（引擎可读格式）
"""

import json
import os
from collections import defaultdict

ETF_DIR = "D:/project/A股投资/数据/ETF日线"
OUT_DIR = "D:/project/A股投资/回测数据/v4.0"

def compute_ma(closes, window):
    """计算移动均线"""
    if len(closes) < window:
        return [0] * len(closes)
    result = [0] * len(closes)
    for i in range(window - 1, len(closes)):
        result[i] = sum(closes[i - window + 1:i + 1]) / window
    return result

def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    # 收集所有ETF数据，按年份分组
    year_data = defaultdict(lambda: {"etfs": {}, "benchmark": []})
    etf_files = [f for f in os.listdir(ETF_DIR) if f.endswith('.json')]

    print(f"找到 {len(etf_files)} 个ETF数据文件")

    for fname in sorted(etf_files):
        code = fname.replace('etf_', '').replace('_daily.json', '')
        with open(os.path.join(ETF_DIR, fname), 'r', encoding='utf-8') as f:
            bars = json.load(f)

        # 为每个日期添加前缀，按年分组
        for bar in bars:
            date = bar['date']
            if len(date) == 8:  # YYYYMMDD
                year = date[:4]
            elif len(date) == 10:  # YYYY-MM-DD
                year = date[:4]
            else:
                continue

            if year not in year_data:
                year_data[year] = {"etfs": {}, "benchmark": []}

            if code not in year_data[year]["etfs"]:
                year_data[year]["etfs"][code] = []

            year_data[year]["etfs"][code].append(bar)

        print(f"  {code}: {len(bars)}条 → 收录")

    # 对每个ETF计算MA并写年份文件
    for year in sorted(year_data.keys()):
        out = year_data[year]

        for code, bars in out["etfs"].items():
            closes = [b['close'] for b in bars]
            ma20 = compute_ma(closes, 20)
            ma60 = compute_ma(closes, 60)
            ma120 = compute_ma(closes, 120)
            ma250 = compute_ma(closes, 250)

            for i, b in enumerate(bars):
                b['ma20'] = round(ma20[i], 4)
                b['ma60'] = round(ma60[i], 4)
                b['ma120'] = round(ma120[i], 4)
                b['ma250'] = round(ma250[i], 4)
                b['amount'] = b.get('amount', 0)

        # 用510300沪深300ETF作为基准（复制到benchmark字段）
        if "510300" in out["etfs"]:
            out["benchmark"] = out["etfs"]["510300"]

        outpath = os.path.join(OUT_DIR, f"year_{year}.json")
        with open(outpath, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False)

        n_etfs = len(out["etfs"])
        total_bars = sum(len(b) for b in out["etfs"].values())
        print(f"  {year}: {n_etfs}只ETF, {total_bars}条日线 → {outpath}")

if __name__ == '__main__':
    main()
