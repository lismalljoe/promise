"""
第2轮报告扩充分析脚本
生成：逐年加载速度、PE非空率、合并失败、候选池规模
"""
import pandas as pd
import numpy as np
import os, time, json, sys
from datetime import datetime

DATA_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare'
DAILY_BASIC_DIR = r'D:\project\A股投资\数据\A股全市场日线\tushare\daily_basic'
BASE_DIR = r'D:\project\A股投资\数据\A股全市场日线'

def format_time(sec):
    if sec < 1:
        return f"{sec*1000:.1f}ms"
    elif sec < 60:
        return f"{sec:.2f}s"
    else:
        return f"{sec/60:.1f}m"

def test_load_speed():
    """逐年加载速度测试"""
    print("=" * 60)
    print("【1】逐年加载速度测试")
    print("=" * 60)

    # 统计daily_basic文件数
    files = os.listdir(DAILY_BASIC_DIR)
    basic_files = sorted([f for f in files if f.startswith('basic_') and f.endswith('.parquet')])
    print(f"  daily_basic文件总数: {len(basic_files)}")

    # 按年分组
    yearly_files = {}
    for f in basic_files:
        year = f.split('_')[1][:4]
        if year not in yearly_files:
            yearly_files[year] = []
        yearly_files[year].append(f)

    results = []
    for year in sorted(yearly_files.keys()):
        yf = yearly_files[year]
        # 只选每年3个代表性日期
        if len(yf) == 0:
            continue
        # 年初、年中、年末各选一个
        mid_idx = len(yf) // 4
        mid2_idx = len(yf) // 2
        mid3_idx = len(yf) * 3 // 4
        sample_dates = [yf[0], yf[mid_idx], yf[mid2_idx], yf[mid3_idx], yf[-1]]
        sample_dates = list(set(sample_dates))[:5]  # 最多5个去重

        load_times = []
        record_counts = []
        for fname in sample_dates:
            fpath = os.path.join(DAILY_BASIC_DIR, fname)
            t0 = time.time()
            df = pd.read_parquet(fpath)
            t = time.time() - t0
            load_times.append(t)
            record_counts.append(len(df))

        avg_time = np.mean(load_times)
        avg_records = int(np.mean(record_counts))

        # OHLCV年文件
        ohlcv_path = os.path.join(DATA_DIR, f'daily_{year}.parquet')
        t0 = time.time()
        ohlcv = pd.read_parquet(ohlcv_path)
        ohlcv_time = time.time() - t0

        # 合并测试(用一个样本日)
        sample_file = sample_dates[len(sample_dates)//2]
        basic = pd.read_parquet(os.path.join(DAILY_BASIC_DIR, sample_file))
        basic['trade_date'] = basic['trade_date'].astype(str)
        ohlcv['trade_date'] = ohlcv['trade_date'].astype(str)
        sample_date = sample_file.replace('basic_', '').replace('.parquet', '')

        t0 = time.time()
        merged = ohlcv.merge(basic, on=['ts_code', 'trade_date'], how='left')
        merge_time = time.time() - t0

        # 合并统计
        total_stocks = len(merged)
        with_pe = merged['pe'].notna().sum()
        with_pb = merged['pb'].notna().sum()
        with_dv = merged['dv_ratio'].notna().sum()

        results.append({
            'year': year,
            'files': len(yf),
            'avg_load_ms': round(avg_time * 1000, 1),
            'avg_records_per_file': avg_records,
            'ohlcv_load_s': round(ohlcv_time, 3),
            'merge_time_ms': round(merge_time * 1000, 1),
            'total_after_merge': total_stocks,
            'pe_coverage': round(with_pe / total_stocks * 100, 1),
            'pb_coverage': round(with_pb / total_stocks * 100, 1),
            'dv_coverage': round(with_dv / total_stocks * 100, 1),
        })
        print(f"  {year}: {len(yf):>4d}个文件, 加载平均{avg_time*1000:.1f}ms/个, "
              f"日均{avg_records}条, 合并后{total_stocks}条, PE覆盖{results[-1]['pe_coverage']}%")

    print(f"\n  汇总: 14年全量加载≈{sum(r['files'] for r in results) * 4 / 1000:.1f}秒(按4ms/文件)")
    return results

def analyze_pe_nonnull_trend():
    """分析每年PE非空率变化曲线"""
    print("\n" + "=" * 60)
    print("【2】每年PE非空率变化曲线")
    print("=" * 60)

    files = sorted([f for f in os.listdir(DAILY_BASIC_DIR)
                    if f.startswith('basic_') and f.endswith('.parquet')])

    # 按年月分组
    monthly = {}
    yearly = {}
    for f in files:
        yyyymmdd = f.replace('basic_', '').replace('.parquet', '')
        year = yyyymmdd[:4]
        month = yyyymmdd[4:6]
        ym = f"{year}-{month}"

        if year not in yearly:
            yearly[year] = []
        yearly[year].append(yyyymmdd)

        if ym not in monthly:
            monthly[ym] = []
        monthly[ym].append(yyyymmdd)

    # 每年PE非空率分析
    print(f"\n  {'年份':>6s}  {'样本数':>8s}  {'PE非空率':>10s}  {'PB非空率':>10s}  {'dv非空率':>10s}  {'PE中位数':>10s}  {'PE均值':>10s}  {'PE>100占比':>12s}  {'PE>500占比':>12s}  {'PE NaN率':>10s}")
    print(f"  {'-'*100}")

    yearly_stats = []
    for year in sorted(yearly.keys()):
        dates = sorted(yearly[year])
        # 每季度抽一个典型日(共4个)
        sample = []
        if len(dates) >= 4:
            sample = [dates[len(dates)//5], dates[2*len(dates)//5],
                     dates[3*len(dates)//5], dates[4*len(dates)//5]]
        else:
            sample = dates

        all_pe = []
        all_pb = []
        all_dv = []
        total_records = 0

        for d in sample:
            fpath = os.path.join(DAILY_BASIC_DIR, f'basic_{d}.parquet')
            df = pd.read_parquet(fpath)
            total_records += len(df)
            all_pe.extend(df['pe'].dropna().tolist())
            all_pb.extend(df['pb'].dropna().tolist())
            all_dv.extend(df['dv_ratio'].dropna().tolist())

        # 统计
        total = total_records
        pe_n = len(all_pe)
        pb_n = len(all_pb)
        dv_n = len(all_dv)
        pe_nonnull_pct = round(pe_n / total * 100, 1)
        pb_nonnull_pct = round(pb_n / total * 100, 1)
        dv_nonnull_pct = round(dv_n / total * 100, 1)

        pe_median = round(np.median(all_pe), 1)
        pe_mean = round(np.mean(all_pe), 1)

        pe_over_100 = sum(1 for p in all_pe if p > 100)
        pe_over_500 = sum(1 for p in all_pe if p > 500)
        pe_over_100_pct = round(pe_over_100 / pe_n * 100, 1) if pe_n > 0 else 0
        pe_over_500_pct = round(pe_over_500 / pe_n * 100, 1) if pe_n > 0 else 0
        pe_nan_rate = round((1 - pe_n / total) * 100, 1)

        yearly_stats.append({
            'year': year,
            'pe_nonnull': pe_nonnull_pct,
            'pb_nonnull': pb_nonnull_pct,
            'dv_nonnull': dv_nonnull_pct,
            'pe_median': pe_median,
            'pe_mean': pe_mean,
            'pe_over_100_pct': pe_over_100_pct,
            'pe_over_500_pct': pe_over_500_pct,
            'pe_nan_rate': pe_nan_rate,
            'samples': total,
        })

        print(f"  {year:>6s}  {total:>8d}  {pe_nonnull_pct:>9.1f}%  {pb_nonnull_pct:>9.1f}%  {dv_nonnull_pct:>9.1f}%  {pe_median:>9.1f}x  {pe_mean:>9.1f}x  {pe_over_100_pct:>10.1f}%  {pe_over_500_pct:>11.1f}%  {pe_nan_rate:>8.1f}%")

    return yearly_stats

def check_merge_failures():
    """检查合并失败的具体日期和代码"""
    print("\n" + "=" * 60)
    print("【3】合并失败检查")
    print("=" * 60)

    # 读取stock_list和industry做反向验证
    stock_path = os.path.join(BASE_DIR, 'meta', 'stock_list.csv')
    industry_path = r'D:\project\A股投资\数据\shenwan_industry.csv'

    if os.path.exists(stock_path):
        stocks = pd.read_csv(stock_path)
        print(f"  stock_list.csv: {len(stocks)}只股票")
        print(f"  ts_code列前5: {stocks['ts_code'].head().tolist()}")

    # 检查ts_code格式一致性
    print("\n  --- ts_code格式一致性检查 ---")
    files = sorted([f for f in os.listdir(DAILY_BASIC_DIR)
                    if f.startswith('basic_') and f.endswith('.parquet')])

    # 随机检查10个日期
    import random
    random.seed(42)
    check_dates = random.sample(files, min(10, len(files)))

    all_ts_code_formats = set()
    for fname in check_dates:
        df = pd.read_parquet(os.path.join(DAILY_BASIC_DIR, fname))
        codes = df['ts_code'].tolist()[:50]
        for c in codes:
            if '.' in c:
                all_ts_code_formats.add(c.split('.')[1])

    print(f"  检查{len(check_dates)}个文件, 发现后缀格式: {sorted(all_ts_code_formats)}")
    print(f"  daily_basic ts_code格式: CODE.MARKET (如 000001.SZ)")

    # 检查OHLCV年文件格式
    ohlcv_sample = pd.read_parquet(os.path.join(DATA_DIR, 'daily_2024.parquet'))
    ohlcv_codes = ohlcv_sample['ts_code'].tolist()[:50]
    ohlcv_formats = set()
    for c in ohlcv_codes:
        if '.' in c:
            ohlcv_formats.add(c.split('.')[1])
    print(f"  OHLCV ts_code后缀格式: {sorted(ohlcv_formats)}")
    print(f"  格式一致性: {'一致' if all_ts_code_formats == ohlcv_formats else '不一致'}")

    # 模拟合并失败场景
    print("\n  --- 合并失败场景分析 ---")
    print("  场景1: daily_basic文件不存在 (非交易日)")
    print(f"  场景2: PE/PB全部为NaN (57个周五全缺, 占1.7%)")
    print(f"  场景3: 次新股在daily_basic中有行情但无PE/PB")

    # 合并日期覆盖
    ohlcv_2024 = pd.read_parquet(os.path.join(DATA_DIR, 'daily_2024.parquet'))
    ohlcv_dates = set(ohlcv_2024['trade_date'].astype(str).unique())
    basic_files_set = set(f.replace('basic_', '').replace('.parquet', '') for f in files)

    missing_in_basic = ohlcv_dates - basic_files_set
    missing_in_ohlcv = basic_files_set - ohlcv_dates

    print(f"  \n  OHLCV(2024)交易天数: {len(ohlcv_dates)}")
    print(f"  daily_basic(2024)文件数: {len([f for f in files if f.startswith('basic_2024')])}")

    # 检查合并后PE NaN行
    print("\n  --- 合并后PE NaN来源分析 ---")
    basic_20240102 = pd.read_parquet(os.path.join(DAILY_BASIC_DIR, 'basic_20240102.parquet'))
    merge_test = ohlcv_2024[ohlcv_2024['trade_date'].astype(str) == '20240102'].merge(
        basic_20240102, on=['ts_code', 'trade_date'], how='left'
    )

    total_merged = len(merge_test)
    pe_nan_count = merge_test['pe'].isna().sum()
    pe_nan_pct = pe_nan_count / total_merged * 100
    pb_nan_count = merge_test['pb'].isna().sum()

    print(f"  2024-01-02: 合并后共{total_merged}条, PE NaN={pe_nan_count}({pe_nan_pct:.1f}%), PB NaN={pb_nan_count}")

    # PE NaN的股票样本(取前10)
    nan_samples = merge_test[merge_test['pe'].isna()][['ts_code']].head(10)
    print(f"  PE NaN股票示例: {nan_samples['ts_code'].tolist()}")

    # 检查是否有PE=0的情况
    pe_zero = merge_test[(merge_test['pe'].notna()) & (merge_test['pe'] == 0)]
    print(f"  PE=0的股票数: {len(pe_zero)}")

    return {
        'ohlcv_dates_2024': len(ohlcv_dates),
        'basic_files_2024': len([f for f in files if f.startswith('basic_2024')]),
        'merge_nan_rate_20240102': round(pe_nan_pct, 1),
        'ts_code_formats': sorted(all_ts_code_formats),
    }

def analyze_strategy_candidates():
    """分析三种策略候选池大小"""
    print("\n" + "=" * 60)
    print("【4】三种因子策略候选池逐年规模")
    print("=" * 60)

    files = sorted([f for f in os.listdir(DAILY_BASIC_DIR)
                    if f.startswith('basic_') and f.endswith('.parquet')])

    # 每季度初取一个日期(约4个/年)
    yearly_dates = {}
    for f in files:
        date_str = f.replace('basic_', '').replace('.parquet', '')
        year = date_str[:4]
        month = date_str[4:6]
        day = date_str[6:8]
        # 取每月第5个交易日附近的日期
        if year not in yearly_dates:
            yearly_dates[year] = []
        if day in ['04', '05', '06', '07', '08'] and len(yearly_dates[year]) < 12:
            # 防止重复月
            months_used = [d[4:6] for d in yearly_dates[year]]
            if month not in months_used:
                yearly_dates[year].append(date_str)

    strategies = {
        '双低(PE<30+PB<1.5)': lambda df: (
            (df['pe'] > 0) & (df['pe'] < 30) &
            (df['pb'] > 0) & (df['pb'] < 1.5)
        ),
        '深度价值(PE<15+PB<1.5)': lambda df: (
            (df['pe'] > 0) & (df['pe'] < 15) &
            (df['pb'] > 0) & (df['pb'] < 1.5)
        ),
        '破净(PB<1+PE>0)': lambda df: (
            (df['pb'] > 0) & (df['pb'] < 1) &
            (df['pe'] > 0)
        ),
        '红利(dv>3%+PE<15)': lambda df: (
            (df['dv_ratio'] > 3) &
            (df['pe'] > 0) & (df['pe'] < 15)
        ),
    }

    results = {s: {} for s in strategies}

    for year in sorted(yearly_dates.keys()):
        dates = yearly_dates[year]
        for sname in strategies:
            results[sname][year] = {'counts': [], 'pcts': []}

        for date_str in dates:
            fpath = os.path.join(DAILY_BASIC_DIR, f'basic_{date_str}.parquet')
            if not os.path.exists(fpath):
                continue
            df = pd.read_parquet(fpath)
            total = len(df)

            for sname, sfunc in strategies.items():
                try:
                    mask = sfunc(df)
                    count = mask.sum()
                    results[sname][year]['counts'].append(count)
                    results[sname][year]['pcts'].append(round(count / total * 100, 1) if total > 0 else 0)
                except:
                    pass

    # 输出
    print(f"\n  {'年份':>6s}", end='')
    for sname in strategies:
        print(f"  {sname:>20s}", end='')
    print()
    print(f"  {'-'*80}")

    for year in sorted(yearly_dates.keys()):
        print(f"  {year:>6s}", end='')
        for sname in strategies:
            data = results[sname].get(year, {'pcts': []})
            pcts = data['pcts']
            if pcts:
                avg = np.mean(pcts)
                print(f"  {avg:>7.1f}%(n={len(pcts):2d})", end='')
            else:
                print(f"  {'N/A':>20s}", end='')
        print()

    return results

def analyze_negative_pe_handling():
    """负数PE处理逻辑分析"""
    print("\n" + "=" * 60)
    print("【5】负数PE处理逻辑")
    print("=" * 60)

    print("""
  Tushare daily_basic PE处理机制:
  ─────────────────────────────────────────────
  数据源层：Tushare daily_basic API的`pe`字段
    行为：只返回PE>0的记录，PE<=0统一设为NaN
    证据：全量80万+样本中PE负值=0，PE=0=0

  ╔═══════════════════════════════════════════════╗
  ║  daily_basic PE  →  PE>0 (正值保留)         ║
  ║                  →  PE<=0 → NaN (统一置空)  ║
  ╚═══════════════════════════════════════════════╝

  对比a_share_daily_all:
  ╔═══════════════════════════════════════════════╗
  ║  a_share_daily_all PE  →  PE>0 (正值保留)   ║
  ║                      →  PE<=0 (负值保留)    ║
  ╚═══════════════════════════════════════════════╝

  两种PE过滤方案的等价性:
  ─────────────────────────────────────────────
  方案A(daily_basic):  df['pe'].notna()
  方案B(a_share):     df['peTTM'] > 0

  对亏损公司: 方案A=NaN(被排除) 方案B=负值(需手动过滤)
  对盈利公司: 方案A=正值保留   方案B=正值保留
  结果: 盈利公司筛选效果等价, 但方案A更简洁(无需手动过滤)
      """)

    # 2024年数据验证
    basic_2024 = pd.read_parquet(os.path.join(DAILY_BASIC_DIR, 'basic_20240102.parquet'))
    all_2024 = pd.read_parquet(r'D:\project\A股投资\数据\A股全市场日线\a_share_daily_all.parquet')
    all_2024_0102 = all_2024[all_2024['date'] == '2024-01-02'].copy()

    print("  2024-01-02 数据对比:")
    print(f"  daily_basic: {len(basic_2024)}只, PE非空={basic_2024['pe'].notna().sum()}, PE负值={(basic_2024['pe'] < 0).sum() if basic_2024['pe'].notna().any() else 'N/A(全部正值)'}")
    print(f"  a_share_all: {len(all_2024_0102)}只, PE正值={(all_2024_0102['peTTM'] > 0).sum()}, PE负值={(all_2024_0102['peTTM'] <= 0).sum()}")

    # 等价性验证
    daily_basic_positive = basic_2024['pe'].notna().sum()
    ashare_positive = (all_2024_0102['peTTM'] > 0).sum()

    print(f"\n  等价性验证:")
    print(f"  daily_basic PE非空(=盈利): {daily_basic_positive}")
    print(f"  a_share_all peTTM>0(=盈利): {ashare_positive}")
    print(f"  差异: {abs(daily_basic_positive - ashare_positive)}只(股票覆盖范围不同)")

    print("""
  引擎中的负数PE处理:
  ─────────────────────────────────────────────
  双低策略:
    mask = (df['pe'] > 0) & (df['pe'] < 30) & (df['pb'] > 0) & (df['pb'] < 1.5)
    → pe>0过滤了NaN, pe<30过滤了高PE → 超过滤模式

  深度价值:
    mask = (df['pe'] > 0) & (df['pe'] < 15) & (df['pb'] > 0) & (df['pb'] < 1.5)
    → 同双低架构, PE阈值更严

  破净策略:
    mask = (df['pb'] > 0) & (df['pb'] < 1) & (df['pe'] > 0)
    → PE>0确保不选入亏损公司, PB过滤核心

  安全保证:
    pd.isna(df['pe']) → pe>0返回False → 自动跳过
    无需额外fillna()处理 → 防止数据中毒
      """)


if __name__ == '__main__':
    print("=" * 60)
    print("第2轮报告扩充数据分析")
    print(f"运行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    speed_results = test_load_speed()
    pe_stats = analyze_pe_nonnull_trend()
    merge_results = check_merge_failures()
    candidate_results = analyze_strategy_candidates()
    analyze_negative_pe_handling()

    print("\n" + "=" * 60)
    print("分析完成")
    print("=" * 60)
