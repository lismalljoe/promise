import pandas as pd
import numpy as np
import os, sys, glob, json
from datetime import datetime

DATA_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare'
BASIC_DIR = os.path.join(DATA_DIR, 'daily_basic')
OUT_DIR = r'D:\project\A股投资\投委会决策\价值投资'

files = sorted(glob.glob(f'{BASIC_DIR}/basic_*.parquet'))
print(f"=== 基础统计 ===")
print(f"总文件数: {len(files)}")
print(f"日期范围: {files[0][-20:-8]} 至 {files[-1][-20:-8]}")

# 年覆盖
yr_counts = {}
for f in files:
    yr = f.split('_')[-1][:4]
    yr_counts[yr] = yr_counts.get(yr, 0) + 1
print(f"\n年覆盖:")
for yr in sorted(yr_counts):
    print(f"  {yr}: {yr_counts[yr]}日 ({yr_counts[yr]/243*100:.0f}%)")

# 抽样读取：每10个文件读1个（约340个文件）
print(f"\n读取抽样数据中...")
sample_files = files[::10]
sample_data = []
for i, f in enumerate(sample_files[:100]):
    df = pd.read_parquet(f)
    df['source_file'] = os.path.basename(f)
    sample_data.append(df)
    if (i+1) % 20 == 0:
        print(f"  已读 {i+1}/{min(100, len(sample_files))}")

df_full = pd.concat(sample_data, ignore_index=True)
print(f"抽样数据: {len(df_full)}行, {df_full['ts_code'].nunique()}只股票")

# 1. 分年非空率
if 'pe' in df_full.columns:
    df_full['year'] = df_full['trade_date'].astype(str).str[:4]
    print(f"\n=== 1. 分年非空率 ===")
    yr_stats = df_full.groupby('year').agg(
        总行数=('pe', 'count'),
        PE非空=('pe', lambda x: x.notna().mean()*100),
        PB非空=('pb', lambda x: x.notna().mean()*100),
        股息非空=('dv_ratio', lambda x: x.notna().mean()*100),
        PE中位数=('pe', lambda x: x.median()),
        PB中位数=('pb', lambda x: x.median()),
        平均股票数=('ts_code', 'nunique'),
    ).round(1)
    print(yr_stats.to_string())

# 2. PE/PB极端值分布
print(f"\n=== 2. 极端值分析 ===")
pe = df_full['pe'].dropna()
pb = df_full['pb'].dropna()

print(f"PE统计:")
print(f"  总样本: {len(pe)}")
print(f"  负值: {(pe < 0).sum()} ({(pe < 0).mean()*100:.1f}%)")
print(f"  零值: {(pe == 0).sum()} ({(pe == 0).mean()*100:.1f}%)")
print(f"  0-10: {((pe > 0) & (pe <= 10)).sum()} ({((pe > 0) & (pe <= 10)).mean()*100:.1f}%)")
print(f"  10-50: {((pe > 10) & (pe <= 50)).sum()} ({((pe > 10) & (pe <= 50)).mean()*100:.1f}%)")
print(f"  50-100: {((pe > 50) & (pe <= 100)).sum()} ({((pe > 50) & (pe <= 100)).mean()*100:.1f}%)")
print(f"  >100: {(pe > 100).sum()} ({(pe > 100).mean()*100:.1f}%)")
print(f"  >500: {(pe > 500).sum()} ({(pe > 500).mean()*100:.1f}%)")
print(f"  最大值: {pe.max():.0f}, 最小值: {pe.min():.0f}")

print(f"\nPB统计:")
print(f"  总样本: {len(pb)}")
print(f"  负值: {(pb < 0).sum()} ({(pb < 0).mean()*100:.1f}%)")
print(f"  零值: {(pb == 0).sum()} ({(pb == 0).mean()*100:.1f}%)")
print(f"  0-1(破净): {((pb > 0) & (pb < 1)).sum()} ({((pb > 0) & (pb < 1)).mean()*100:.1f}%)")
print(f"  1-2: {((pb >= 1) & (pb < 2)).sum()} ({((pb >= 1) & (pb < 2)).mean()*100:.1f}%)")
print(f"  2-5: {((pb >= 2) & (pb < 5)).sum()} ({((pb >= 2) & (pb < 5)).mean()*100:.1f}%)")
print(f"  >5: {(pb >= 5).sum()} ({(pb >= 5).mean()*100:.1f}%)")
print(f"  >10: {(pb > 10).sum()} ({(pb > 10).mean()*100:.1f}%)")
print(f"  最大值: {pb.max():.2f}")

# 3. 缺失模式
print(f"\n=== 3. 缺失模式 ===")
pe_null = df_full[df_full['pe'].isna()]
if len(pe_null) > 0:
    print(f"PE缺失: {len(pe_null)}行 ({len(pe_null)/len(df_full)*100:.1f}%)")
    yr_null = pe_null.groupby(pe_null['trade_date'].astype(str).str[:4]).size()
    print("  缺年份布:")
    for yr, cnt in sorted(yr_null.items()):
        total = yr_counts.get(yr, 1)
        print(f"    {yr}: {cnt}行 ({cnt/df_full[df_full['year']==yr].shape[0]*100:.1f}%)")

    top_null_stocks = pe_null['ts_code'].value_counts().head(10)
    print(f"\n  PE缺失最多的10只股票:")
    for code, cnt in top_null_stocks.items():
        print(f"    {code}: {cnt}次")

# 4. 年化候选池规模
print(f"\n=== 4. 策略候选池逐年规模 ===")
def calc_pool_sizes(df, label):
    """按年计算各策略候选数量"""
    pe_pos = df[df['pe'] > 0].copy()
    pb_pos = df[df['pb'] > 0].copy()

    pe_lo = pe_pos['pe'].quantile(0.10)
    pe_hi = pe_pos['pe'].quantile(0.50)
    pb_mid = pb_pos['pb'].median()

    dbl = len(pe_pos[(pe_pos['pe'] >= pe_lo) & (pe_pos['pe'] <= pe_hi) & (pe_pos['pb'] <= pb_mid)])
    dv = len(pe_pos[(pe_pos['pe'] <= 15) & (pe_pos['pb'] <= 1.5)])
    pon = len(pb_pos[pb_pos['pb'] < 1])
    total = len(df)

    return {
        'total': total,
        'dbl': dbl, 'dbl_pct': dbl/total*100,
        'dv': dv, 'dv_pct': dv/total*100,
        'pon': pon, 'pon_pct': pon/total*100,
    }

# 按年分组计算
df_full['year'] = df_full['trade_date'].astype(str).str[:4]
yr_pools = df_full.groupby('year', group_keys=False).apply(calc_pool_sizes, label='')
pool_df = pd.DataFrame(yr_pools.tolist(), index=yr_pools.index)
print("年份 | 总样本 | 双低(PE10-50+PB<中位) | 深度价值(PE<15+PB<1.5) | 破净(PB<1)")
for yr in sorted(pool_df.index):
    r = pool_df.loc[yr]
    print(f"{yr} | {r['total']} | {r['dbl']}({r['dbl_pct']:.0f}%) | {r['dv']}({r['dv_pct']:.0f}%) | {r['pon']}({r['pon_pct']:.0f}%)")

# 5. 交叉验证：3只代表股票
print(f"\n=== 5. 交叉验证 ===")
stocks_to_check = ['600519.SH', '601398.SH', '002415.SZ']
names = {'600519.SH': '贵州茅台', '601398.SH': '工商银行', '002415.SZ': '海康威视'}

for code in stocks_to_check:
    print(f"\n  {code} ({names[code]})")
    stock_data = df_full[df_full['ts_code'] == code].copy()
    stock_data = stock_data.sort_values('trade_date')
    if len(stock_data) > 0:
        last = stock_data.iloc[-1]
        pe_range = (stock_data['pe'].min(), stock_data['pe'].max()) if 'pe' in stock_data else (None, None)
        print(f"    数据行数: {len(stock_data)}")
        print(f"    最近PE: {last.get('pe', 'N/A')}, PB: {last.get('pb', 'N/A')}")
        print(f"    PE范围: {pe_range}")
        print(f"    股息率: {last.get('dv_ratio', 'N/A')}")
    else:
        print(f"    未在样本中找到")

# 6. ROE/财务指标存在性检查
print(f"\n=== 6. 补充数据存在性 ===")
fina_dir = os.path.join(DATA_DIR, 'fina_indicator')
if os.path.exists(fina_dir):
    fina_files = sorted(glob.glob(f'{fina_dir}/*.parquet'))
    print(f"  fina_indicator: {len(fina_files)}文件")
    if fina_files:
        fdf = pd.read_parquet(fina_files[-1])
        print(f"  最近文件列: {list(fna_df.columns)[:10]}")
        print(f"  行数: {len(fna_df)}")
else:
    print(f"  fina_indicator: 目录不存在")

# 指数
idx_dir = os.path.join(DATA_DIR, 'index_daily')
if os.path.exists(idx_dir):
    idx_files = sorted(glob.glob(f'{idx_dir}/*.parquet'))
    print(f"  index_daily: {len(idx_files)}文件")

# 宏观
macro_dir = os.path.join(DATA_DIR, 'macro')
if os.path.exists(macro_dir):
    macro_files = sorted(glob.glob(f'{macro_dir}/*.*'))
    print(f"  macro: {len(macro_files)}文件")

print(f"\n=== 完成 ===")
