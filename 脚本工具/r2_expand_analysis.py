"""
R2 expansion analysis: load speed, full-year PE non-null rate, merge test, candidate pools
Task #12: Extend R2 report to >40KB with empirical data
"""
import pandas as pd
import numpy as np
import os, sys, glob, time
from datetime import datetime

DATA_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare'
BASIC_DIR = os.path.join(DATA_DIR, 'daily_basic')
OHLCV_DIR = os.path.join(DATA_DIR, 'daily')
OUT_DIR = r'D:\project\A股投资\数据\A股全市场日线'

files = sorted(glob.glob(f'{BASIC_DIR}/basic_*.parquet'))
print(f"Total daily_basic files: {len(files)}")
print(f"Date range: {os.path.basename(files[0])[6:14]} to {os.path.basename(files[-1])[6:14]}")

# ============================
# 1. LOAD SPEED TEST
# ============================
print("\n" + "="*60)
print("SECTION 1: LOAD SPEED TEST")
print("="*60)

for batch_size in [1, 5, 10, 20, 50]:
    batch = files[:batch_size]
    t0 = time.time()
    dfs = []
    for f in batch:
        dfs.append(pd.read_parquet(f))
    df = pd.concat(dfs, ignore_index=True)
    elapsed = time.time() - t0
    rows = len(df)
    print(f"  Batch {batch_size} files: {elapsed:.3f}s ({elapsed/batch_size:.4f}s/file, {rows} rows, {rows/elapsed:.0f} rows/s)")

# Single large file timing (most recent year has most stocks)
t0 = time.time()
df_latest = pd.read_parquet(files[-1])
t1 = time.time()
print(f"  Latest file ({os.path.basename(files[-1])}): {t1-t0:.4f}s, {len(df_latest)} rows, {df_latest['ts_code'].nunique()} stocks")

t0 = time.time()
for f in files[-5:]:
    pd.read_parquet(f)
t1 = time.time()
print(f"  Last 5 files (2025+): {(t1-t0)/5:.4f}s/file avg")

# ============================
# 2. FULL-YEAR PE NON-NULL RATE (every 5th file)
# ============================
print("\n" + "="*60)
print("SECTION 2: FULL-YEAR PE NON-NULL RATE (EVERY 5TH FILE)")
print("="*60)

sample_step = 5
sample_files = files[::sample_step]
print(f"Total sample files: {len(sample_files)} (every {sample_step}th, ~{sample_step*100//len(files)*100 if len(files)>0 else 0}% of total)")

yr_data = {}
for f in sample_files:
    df = pd.read_parquet(f)
    date_str = str(df['trade_date'].iloc[0]) if 'trade_date' in df.columns else os.path.basename(f)[6:14]
    yr = date_str[:4]

    if yr not in yr_data:
        yr_data[yr] = {'total_stocks': [], 'pe_nonnull_pct': [], 'pb_nonnull_pct': [],
                       'dv_nonnull_pct': [], 'pe_median': [], 'pb_median': [],
                       'neg_pe_pct': [], 'stocks_per_day': []}

    total = len(df)
    yr_data[yr]['total_stocks'].append(total)
    yr_data[yr]['stocks_per_day'].append(df['ts_code'].nunique())

    if 'pe' in df.columns:
        pe_nn = df['pe'].notna().mean() * 100
        yr_data[yr]['pe_nonnull_pct'].append(pe_nn)
        yr_data[yr]['pe_median'].append(df['pe'].median())

        # Check for actual negative PE values
        pe_vals = df['pe'].dropna()
        neg_pct = (pe_vals < 0).mean() * 100 if len(pe_vals) > 0 else 0
        yr_data[yr]['neg_pe_pct'].append(neg_pct)

    if 'pb' in df.columns:
        yr_data[yr]['pb_nonnull_pct'].append(df['pb'].notna().mean() * 100)
        yr_data[yr]['pb_median'].append(df['pb'].median())

    if 'dv_ratio' in df.columns:
        yr_data[yr]['dv_nonnull_pct'].append(df['dv_ratio'].notna().mean() * 100)

print(f"\n{'Year':<6} {'Samples':<8} {'Avg Stocks':<12} {'PE Nonnull%':<14} {'PB Nonnull%':<14} {'Div Nonnull%':<14} {'PE Med':<8} {'PB Med':<8}")
print("-"*90)
for yr in sorted(yr_data.keys()):
    d = yr_data[yr]
    n = len(d['pe_nonnull_pct'])
    avg_stocks = np.mean(d['stocks_per_day'])
    pe_nn = np.mean(d['pe_nonnull_pct'])
    pb_nn = np.mean(d['pb_nonnull_pct'])
    dv_nn = np.mean(d['dv_nonnull_pct'])
    pe_med = np.mean(d['pe_median'])
    pb_med = np.mean(d['pb_median'])
    neg_pe = np.mean(d['neg_pe_pct'])
    print(f"{yr:<6} {n:<8} {avg_stocks:<12.0f} {pe_nn:<14.1f} {pb_nn:<14.1f} {dv_nn:<14.1f} {pe_med:<8.1f} {pb_med:<8.1f}")
    if neg_pe > 0:
        print(f"{'':6} {'':8} {'':12} NegPE={neg_pe:.2f}%")

# ============================
# 3. MERGE TEST: daily_basic + OHLCV
# ============================
print("\n" + "="*60)
print("SECTION 3: MERGE TEST (daily_basic + OHLCV)")
print("="*60)

# Test merging with a subset of dates
test_dates = [
    '20150601', '20150701', '20150801',  # 2015 crash period
    '20170101', '20170501', '20170901',  # 2017 potential gap period
    '20240102', '20240601', '20241201',  # 2024 recent
]

for test_date in test_dates:
    basic_file = os.path.join(BASIC_DIR, f'basic_{test_date}.parquet')
    ohlcv_file = os.path.join(OHLCV_DIR, f'daily_{test_date}.parquet')

    basic_exists = os.path.exists(basic_file)
    ohlcv_exists = os.path.exists(ohlcv_file)

    if not basic_exists or not ohlcv_exists:
        missing = []
        if not basic_exists: missing.append('basic')
        if not ohlcv_exists: missing.append('ohlcv')
        print(f"  {test_date}: EXCLUDED ({' + '.join(missing)} missing)")
        continue

    try:
        df_basic = pd.read_parquet(basic_file)
        df_ohlcv = pd.read_parquet(ohlcv_file)

        # Merge on ts_code
        df_merged = pd.merge(df_ohlcv, df_basic, on='ts_code', how='left', suffixes=('', '_basic'))

        basic_cols = [c for c in df_basic.columns if c != 'ts_code']
        if 'trade_date' in df_basic.columns:
            basic_cols.remove('trade_date')

        # Check merge quality
        ohlcv_count = len(df_ohlcv)
        merged_count = len(df_merged)

        if 'pe' in df_basic.columns:
            # Stocks with PE data
            with_pe = df_merged['pe'].notna().sum()
            # Stocks without PE data
            without_pe = ohlcv_count - with_pe
        else:
            with_pe = ohlcv_count
            without_pe = 0

        # Quantify missing data - stocks in OHLCV but not in daily_basic
        missing_basic = ohlcv_count - merged_count if merged_count < ohlcv_count else 0

        print(f"  {test_date}: OK | OHLCV={ohlcv_count} | Basic={len(df_basic)} | "
              f"Merged={merged_count} | PE_found={with_pe} | PE_missing={without_pe}")

        if without_pe > 0 and 'pe' in df_basic.columns:
            # Sample some stocks without PE
            missing_pe = df_merged[df_merged['pe'].isna()]['ts_code'].head(5).tolist()
            print(f"    Missing PE samples: {missing_pe}")

    except Exception as e:
        print(f"  {test_date}: ERROR - {e}")

# ============================
# 4. COMPREHENSIVE CANDIDATE POOL (wider sampling, per year)
# ============================
print("\n" + "="*60)
print("SECTION 4: CANDIDATE POOL BY YEAR (monthly sampling, every ~20th day)")
print("="*60)

# Use wider sampling for pool estimates (every 10th file)
pool_sample = files[::10]
print(f"Pool sample files: {len(pool_sample)}")

for yr in sorted(yr_data.keys()):
    yr_files = [f for f in pool_sample if os.path.basename(f)[6:10] == yr]
    if len(yr_files) < 5:
        # If too few, use every 5th or direct
        yr_files = [f for f in files if os.path.basename(f)[6:10] == yr]
        yr_files = yr_files[::max(1, len(yr_files)//10)]

    yr_pools = []
    for f in yr_files:
        df = pd.read_parquet(f)
        total = len(df)

        pe_pos = df[df['pe'] > 0]
        pb_pos = df[df['pb'] > 0]

        if len(pe_pos) < 50 or len(pb_pos) < 50:
            continue

        # 双低: PE 10-50分位 + PB < 30分位
        pe_lo = pe_pos['pe'].quantile(0.10)
        pe_hi = pe_pos['pe'].quantile(0.50)
        pb_30 = pb_pos['pb'].quantile(0.30)

        dbl = len(pe_pos[(pe_pos['pe'] >= pe_lo) & (pe_pos['pe'] <= pe_hi) & (pe_pos['pb'] <= pb_30)])

        # 深度价值: PE<15 + PB<1.5
        dv = len(pe_pos[(pe_pos['pe'] <= 15) & (pe_pos['pb'] <= 1.5)])

        # 破净: PB<1
        pon = len(pb_pos[pb_pos['pb'] < 1])

        # PE<15 (single factor)
        pe_low = len(pe_pos[pe_pos['pe'] <= 15])

        # PB<1.5 (single factor)
        pb_low_len = len(pb_pos[pb_pos['pb'] <= 1.5])

        yr_pools.append({
            'total': total,
            'stocks': df['ts_code'].nunique(),
            'dbl': dbl, 'dbl_pct': dbl/total*100,
            'dv': dv, 'dv_pct': dv/total*100,
            'pon': pon, 'pon_pct': pon/total*100,
            'pe_low': pe_low, 'pe_low_pct': pe_low/total*100,
            'pb_low': pb_low_len, 'pb_low_pct': pb_low_len/total*100,
        })

    if yr_pools:
        avg = {k: np.mean([p[k] for p in yr_pools]) for k in yr_pools[0].keys()}
        print(f"  {yr} ({len(yr_pools)} samples): Stocks={avg['stocks']:.0f} | "
              f"双低={avg['dbl']:.0f}({avg['dbl_pct']:.1f}%) | "
              f"深度价值={avg['dv']:.0f}({avg['dv_pct']:.1f}%) | "
              f"破净={avg['pon']:.0f}({avg['pon_pct']:.1f}%) | "
              f"PE<15={avg['pe_low']:.0f}({avg['pe_low_pct']:.1f}%)")

# ============================
# 5. NEGATIVE PE DEEP DIVE
# ============================
print("\n" + "="*60)
print("SECTION 5: NEGATIVE PE DEEP DIVE")
print("="*60)

# Check a broad sample for any PE negatives
all_pe = []
all_pb = []
all_dv = []
for f in files[::30]:  # every 30th file = ~113 files
    df = pd.read_parquet(f)
    for col in ['pe', 'pb', 'dv_ratio']:
        if col in df.columns:
            vals = df[col].dropna()
            if col == 'pe':
                all_pe.extend(vals.tolist())
            elif col == 'pb':
                all_pb.extend(vals.tolist())
            elif col == 'dv_ratio':
                all_dv.extend(vals.tolist())

all_pe = np.array(all_pe)
all_pb = np.array(all_pb)
all_dv = np.array(all_dv)

print(f"PE: total={len(all_pe)}, negative={(all_pe < 0).sum()}, zero={(all_pe == 0).sum()}, >0={(all_pe > 0).sum()}")
print(f"  Min PE: {all_pe.min():.2f}, Max PE: {all_pe.max():.2f}")
if len(all_pe) > 0:
    pe_pos_only = all_pe[all_pe > 0]
    print(f"  PE>0: min={pe_pos_only.min():.2f}, max={pe_pos_only.max():.2f}, "
          f"median={np.median(pe_pos_only):.2f}, mean={np.mean(pe_pos_only):.2f}")

# Confirmation: are there ANY negative PEs?
# Per the script output expectation - Tushare marks negative PE as null
# Let's verify this exhaustively

# Check 5 specific known-loss stocks
known_loss_stocks = ['600733.SH', '000981.SZ', '300495.SZ', '002447.SZ', '600260.SH']
print(f"\n  Known loss stocks check (if in data):")
for f in files[-100:]:  # recent 100 days
    df = pd.read_parquet(f)
    for code in known_loss_stocks:
        row = df[df['ts_code'] == code]
        if len(row) > 0:
            pe_val = row['pe'].iloc[0]
            pb_val = row['pb'].iloc[0]
            print(f"    {code} on {os.path.basename(f)[6:14]}: PE={pe_val}, PB={pb_val}")
            break  # only show first date found

# PB extreme values analysis
print(f"\n  PB: total={len(all_pb)}, negative={(all_pb < 0).sum()}, zero={(all_pb == 0).sum()}")
print(f"  PB<1 (破净): {((all_pb > 0) & (all_pb < 1)).sum()} ({(all_pb > 0 & (all_pb < 1)).mean()*100:.1f}% of positive)")
print(f"  PB>10: {(all_pb > 10).sum()} ({(all_pb > 10).mean()*100:.1f}%)")
print(f"  PB>50: {(all_pb > 50).sum()} ({(all_pb > 50).mean()*100:.1f}%)")
print(f"  PB>100: {(all_pb > 100).sum()} ({(all_pb > 100).mean()*100:.1f}%)")
print(f"  PB>500: {(all_pb > 500).sum()} ({(all_pb > 500).mean()*100:.1f}%)")

# Quantile analysis
for pct in [1, 5, 10, 25, 50, 75, 90, 95, 99, 99.5]:
    print(f"  PE P{pct}: {np.percentile(all_pe, pct):.1f}  PB P{pct}: {np.percentile(all_pb, pct):.2f}")

# Check if PB <= 0 records exist
pb_nonpos = all_pb[all_pb <= 0]
print(f"\n  PB<=0 records: {len(pb_nonpos)}")
if len(pb_nonpos) > 0:
    print(f"  PB<=0 stats: min={pb_nonpos.min():.2f}, values={pb_nonpos[:10].tolist()}")

# ============================
# 6. MARKET CAP ANALYSIS (bonus for report depth)
# ============================
print("\n" + "="*60)
print("SECTION 6: MARKET CAP DISTRIBUTION (2024 sample)")
print("="*60)

# Read a few recent months for market cap distribution
recent_files = [f for f in files if '2024' in f][-60:]  # last 60 days of 2024
recent_data = []
for f in recent_files:
    recent_data.append(pd.read_parquet(f))
if recent_data:
    df_recent = pd.concat(recent_data, ignore_index=True)
    if 'total_mv' in df_recent.columns:
        mv = df_recent['total_mv'].dropna()
        print(f"  Market cap (total_mv): median={mv.median()/1e8:.1f}亿")
        for pct in [10, 25, 50, 75, 90]:
            print(f"    P{pct}: {mv.quantile(pct/100)/1e8:.1f}亿")

        # Small cap distribution
        small_cap = (mv < 50e8).mean() * 100  # <50亿
        mid_cap = ((mv >= 50e8) & (mv < 200e8)).mean() * 100
        large_cap = (mv >= 200e8).mean() * 100
        print(f"  Size distribution:")
        print(f"    小盘(<50亿): {small_cap:.1f}%")
        print(f"    中盘(50-200亿): {mid_cap:.1f}%")
        print(f"    大盘(>200亿): {large_cap:.1f}%")

        # Correlation: PB vs total_mv
        pb_mv = df_recent[['pb', 'total_mv']].dropna()
        if len(pb_mv) > 1000:
            corr = pb_mv['pb'].corr(pb_mv['total_mv'])
            print(f"  PB vs MarketCap correlation: {corr:.3f}")

    if 'circ_mv' in df_recent.columns:
        cmv = df_recent['circ_mv'].dropna()
        print(f"\n  Circulating mkt cap: median={cmv.median()/1e8:.1f}亿")
        liq_ratio = (cmv / mv).mean() * 100 if 'total_mv' in df_recent.columns else 'N/A'
        print(f"  Avg liquidity ratio (circ/total): {liq_ratio:.1f}%")

# ============================
# 7. DIVIDEND RATE DETAILED
# ============================
print("\n" + "="*60)
print("SECTION 7: DIVIDEND YIELD DETAILED ANALYSIS")
print("="*60)

if len(all_dv) > 0:
    dv_pos = all_dv[all_dv > 0]
    print(f"  Dividend yield >0: {len(dv_pos)}/{len(all_dv)} ({len(dv_pos)/len(all_dv)*100:.1f}%)")
    print(f"  Dividend yield (when >0): median={np.median(dv_pos):.2f}%, mean={np.mean(dv_pos):.2f}%")
    for pct in [10, 25, 50, 75, 90]:
        print(f"    P{pct}: {np.percentile(dv_pos, pct):.2f}%")
    # High dividend
    high_div = (dv_pos > 5).mean() * 100
    very_high_div = (dv_pos > 10).mean() * 100
    print(f"  >5% yield: {high_div:.1f}% of dividend-paying stocks")
    print(f"  >10% yield: {very_high_div:.1f}% of dividend-paying stocks")

print("\n" + "="*60)
print("ALL ANALYSIS COMPLETE")
print("="*60)
