import pandas as pd
import os, sys, glob, numpy as np

DATA_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare\daily_basic'
files = sorted(glob.glob(f'{DATA_DIR}/basic_*.parquet'))
print(f"Total files: {len(files)}")
print(f"Date range: {files[0][-20:-8]} to {files[-1][-20:-8]}")

# Year coverage
years = {}
for f in files:
    yr = f.split('_')[-1][:4]
    years[yr] = years.get(yr, 0) + 1
print(f"\n年覆盖:")
for yr in sorted(years):
    print(f"  {yr}: {years[yr]}日")

# Sample: read every 30th file for quick quality check
sample_files = files[::30]
sample_data = []
for f in sample_files[:30]:
    df = pd.read_parquet(f)
    sample_data.append(df)
df_sample = pd.concat(sample_data) if sample_data else pd.DataFrame()

if len(df_sample) > 0:
    print(f"\n抽样数据: {len(df_sample)}行, {df_sample['ts_code'].nunique()}只股票")
    for col in ['pe', 'pb', 'dv_ratio', 'dv_ttm', 'total_mv', 'circ_mv', 'turnover_rate']:
        if col in df_sample.columns:
            nonnull = df_sample[col].notna().mean() * 100
            print(f"  {col}: 非空率 {nonnull:.1f}%")

# Read first 500 files for more detailed distribution analysis
first_500 = files[:500]
data_500 = []
for f in first_500:
    df = pd.read_parquet(f)
    data_500.append(df)
df500 = pd.concat(data_500) if data_500 else pd.DataFrame()

if len(df500) > 0:
    print(f"\n前500日数据: {len(df500)}行")
    for col in ['pe', 'pb']:
        if col in df500.columns:
            vals = df500[col].dropna()
            print(f"\n{col}分布:")
            print(f"  中位数: {vals.median():.2f}")
            for p in [5, 10, 25, 50, 75, 90, 95]:
                print(f"  P{p}: {vals.quantile(p/100):.2f}")
            print(f"  正数占比: {(vals > 0).mean() * 100:.1f}%")
            print(f"  0-15占比: {((vals > 0) & (vals <= 15)).mean() * 100:.1f}%")

# Strategy feasibility estimates (weighted by sample)
if len(df500) > 0:
    pe = df500['pe'].dropna()
    pb = df500['pb'].dropna()

    # 双低: PE低+PB低
    pe_lo, pe_hi = pe.quantile(0.10), pe.quantile(0.50)
    pb_lo = pb.quantile(0.30)
    dbl_low = ((pe >= pe_lo) & (pe <= pe_hi) & (pb <= pb_lo)).sum() / len(df500)
    print(f"\n策略可行性评估 (基于500日抽样):")
    print(f"  总样本: {len(df500)}")
    print(f"  双低(PE 10-50分位+PB<30分位): {dbl_low*100:.1f}% ({int(dbl_low*len(df500))}只)")

    # 深度价值: PE<15+PB<1.5
    dv = ((pe > 0) & (pe <= 15) & (pb > 0) & (pb <= 1.5)).sum() / len(df500)
    print(f"  深度价值(PE 0-15+PB 0-1.5): {dv*100:.1f}% ({int(dv*len(df500))}只)")

    # 破净: PB<1
    po_net = (pb < 1).sum() / len(df500)
    print(f"  破净(PB<1): {po_net*100:.1f}% ({int(po_net*len(df500))}只)")

print("\nDone!")
