#!/usr/bin/env python3
"""将现有ETF日线JSON转为Parquet，适配个股引擎格式"""
import json, os, sys
import pandas as pd
import numpy as np

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据", "ETF日线")
OUT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据", "A股全市场日线", "a_share_daily_all.parquet")

os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)

all_data = []
for fname in sorted(os.listdir(DATA_DIR)):
    if not fname.endswith('.json'):
        continue
    code = fname.replace('etf_', '').replace('_daily.json', '')
    with open(os.path.join(DATA_DIR, fname)) as f:
        raw = json.load(f)

    rows = []
    for r in raw:
        rows.append({
            'date': r['date'],
            'code': code,
            'open': float(r['open']),
            'high': float(r['high']),
            'low': float(r['low']),
            'close': float(r['close']),
            'volume': float(r.get('volume', 0)),
            'amount': float(r.get('amount', 0)) if 'amount' in r else float(r.get('volume', 0)) * float(r['close']),
            'turn': 0.05,  # ETF换手率统一标记为通过（实际回测不依赖此字段）
            'pctChg': 0.0,  # will compute below
            'peTTM': np.nan,
            'pbMRQ': np.nan,
        })

    df = pd.DataFrame(rows)
    df['date'] = pd.to_datetime(df['date'])
    df['pctChg'] = df['close'].pct_change() * 100
    all_data.append(df)

df_all = pd.concat(all_data, ignore_index=True)
df_all.to_parquet(OUT_FILE, compression='lz4', index=False)

mb = os.path.getsize(OUT_FILE) / 1024 / 1024
print(f"转换完成: {OUT_FILE} ({mb:.1f}MB)")
print(f"  {len(df_all):,}行, {df_all['code'].nunique()}只")
print(f"  {df_all['date'].min()} ~ {df_all['date'].max()}")
