import pandas as pd
import numpy as np
import os, sys, glob

DATA_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare'
BASIC_DIR = os.path.join(DATA_DIR, 'daily_basic')

# 策略2：按月份采样——每年读2个月（6月和12月）
print("=== 按月采样的全周期检查 ===")
files = sorted(glob.glob(f'{BASIC_DIR}/basic_*.parquet'))

sample_data = []
for f in files:
    base = os.path.basename(f)
    mm = base[12:14]  # 从basic_YYYYMMDD中提取MM
    if mm in ['06', '12']:  # 每年6月和12月
        df = pd.read_parquet(f)
        sample_data.append(df)

df_all = pd.concat(sample_data, ignore_index=True)
df_all['year'] = df_all['trade_date'].astype(str).str[:4]
print(f"总行数: {len(df_all)}, 股票数: {df_all['ts_code'].nunique()}")
print(f"年份范围: {df_all['year'].min()} - {df_all['year'].max()}")

# 分年非空率
print(f"\n=== 分年非空率（6月/12月样本） ===")
yr_stats = df_all.groupby('year').agg(
    行数=('ts_code', 'count'),
    股票数=('ts_code', 'nunique'),
    PE非空=('pe', lambda x: x.notna().mean()*100),
    PB非空=('pb', lambda x: x.notna().mean()*100),
    股息非空=('dv_ratio', lambda x: x.notna().mean()*100),
    PE中位数=('pe', lambda x: x.median()),
    PB中位数=('pb', lambda x: x.median()),
    PE_mean=('pe', lambda x: x.mean()),
    PE_std=('pe', lambda x: x.std()),
).round(1)
print(yr_stats.to_string())

# PE<0占比
print(f"\n=== PE异常值统计 ===")
pe_all = df_all['pe']
print(f"PE负值占比: {(pe_all < 0).sum()} ({(pe_all < 0).mean()*100:.1f}%)")
print(f"PE零值占比: {(pe_all == 0).sum()} ({(pe_all == 0).mean()*100:.1f}%)")

# 按年分
pe_yr = df_all.groupby('year')['pe']
print(f"\n年PE负值占比:")
for yr, grp in pe_yr:
    neg = (grp < 0).mean() * 100
    print(f"  {yr}: {neg:.1f}% ({int(len(grp)*neg/100)}/{len(grp)})")

# PB异常
print(f"\nPB异常值:")
pb_all = df_all['pb']
print(f"PB负值占比: {(pb_all < 0).sum()} ({(pb_all < 0).mean()*100:.2f}%)")
print(f"PB>100: {(pb_all > 100).sum()} ({((pb_all > 100).mean()*100):.2f}%)")
extreme_pb = df_all[df_all['pb'] > 100]
if len(extreme_pb) > 0:
    print(f"  PB前5:")
    for _, r in extreme_pb.nlargest(5, 'pb').iterrows():
        print(f"    {r['ts_code']}: PB={r['pb']:.0f} (date={r['trade_date']})")

# 破净率逐年
print(f"\n=== 破净率(PB<1)逐年 ===")
pb_pos = df_all[df_all['pb'] > 0].copy()
for yr in sorted(pb_pos['year'].unique()):
    sub = pb_pos[pb_pos['year'] == yr]
    pct = (sub['pb'] < 1).mean() * 100
    print(f"  {yr}: {pct:.1f}%")

# 候选池规模逐年
print(f"\n=== 策略候选池逐年 ===")
pe_pos = df_all[df_all['pe'] > 0].copy()
pb_pos2 = df_all[df_all['pb'] > 0].copy()
for yr in sorted(pe_pos['year'].unique()):
    pe_yr = pe_pos[pe_pos['year'] == yr]
    pb_yr = pb_pos2[pb_pos2['year'] == yr]
    pe_lo = pe_yr['pe'].quantile(0.10)
    pe_hi = pe_yr['pe'].quantile(0.50)
    pb_mid = pb_yr['pb'].median()

    dbl = len(pe_yr[(pe_yr['pe'] >= pe_lo) & (pe_yr['pe'] <= pe_hi) & (pe_yr['pb'] <= pb_mid)])
    dv = len(pe_yr[(pe_yr['pe'] <= 15) & (pe_yr['pb'] <= 1.5)])
    pon = len(pb_yr[pb_yr['pb'] < 1])
    n_stocks = pe_yr['ts_code'].nunique()
    print(f"  {yr}: {n_stocks}只 | 双低={dbl} | 深度价值={dv} | 破净={pon}")

# 交叉验证(2024年末数据)
print(f"\n=== 交叉验证（2024年12月） ===")
dec2024 = df_all[(df_all['year'] == '2024') & (df_all['trade_date'].astype(str).str[4:8] == '1230') | (df_all['trade_date'].astype(str).str[4:8] == '1231')]
if len(dec2024) > 0:
    stocks = {'600519.SH': '贵州茅台', '601398.SH': '工商银行', '002415.SZ': '海康威视'}
    for code, name in stocks.items():
        row = dec2024[dec2024['ts_code'] == code]
        if len(row) > 0:
            r = row.iloc[0]
            print(f"  {name}({code}): PE={r['pe']:.1f} PB={r['pb']:.2f} 股息={r.get('dv_ratio', 'N/A')}")
        else:
            print(f"  {name}({code}): 未找到")

# ROE/财务指标检查
print(f"\n=== 财务指标(fina_indicator) ===")
fina_dir = os.path.join(DATA_DIR, 'fina_indicator')
if os.path.exists(fina_dir):
    fina_files = sorted(glob.glob(f'{fina_dir}/*.parquet'))
    print(f"  文件数: {len(fina_files)}")
    for f in fina_files[:5]:
        size = os.path.getsize(f) / 1024
        df_f = pd.read_parquet(f)
        print(f"  {os.path.basename(f)}: {len(df_f)}行, {df_f.columns[:8].tolist()}")
else:
    print(f"  fina_indicator目录不存在: {fina_dir}")

print(f"\n=== 完成 ===")
