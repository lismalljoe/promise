#!/usr/bin/env python3
"""
Promise 全市场A股日线数据下载 v2
================================
数据源: baostock (免费/无需注册)
修复: 分批登录(每200只) + 断线重连 + 断点续传

用法:
  python3 -u download_a_share_daily.py --year 2024
  python3 -u download_a_share_daily.py --start 2005 --end 2026
"""
import argparse
import os
import sys
import time

try:
    import baostock as bs
except ImportError:
    print("pip3 install baostock --break-system-packages")
    sys.exit(1)
try:
    import pandas as pd
except ImportError:
    print("pip3 install pandas --break-system-packages")
    sys.exit(1)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据", "A股全市场日线")
RAW_DIR = os.path.join(DATA_DIR, "raw")
META_DIR = os.path.join(DATA_DIR, "meta")
os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs(META_DIR, exist_ok=True)

FIELDS = "date,code,open,high,low,close,preclose,volume,amount,adjustflag,turn,tradestatus,pctChg,peTTM,pbMRQ,psTTM,pcfNcfTTM,isST"
BATCH_SIZE = 200  # 每批200只后重新登录


def get_all_stocks():
    """获取全A股股票列表"""
    bs.login()
    rs = bs.query_stock_basic()
    stocks = []
    while (rs.error_code == '0') & rs.next():
        row = rs.get_row_data()
        code, name, ipo, _, stype, status = row[0], row[1], row[2], row[3], row[4], row[5]
        if stype == "1" and status == "1" and not code.startswith("bj"):
            stocks.append({"code": code, "name": name, "ipo_date": ipo})
    bs.logout()
    return stocks


def query_one(code, start_date, end_date):
    """下载单只股票日线"""
    rs = bs.query_history_k_data_plus(code, FIELDS,
        start_date=start_date, end_date=end_date,
        frequency="d", adjustflag="2")
    rows = []
    while (rs.error_code == '0') & rs.next():
        rows.append(rs.get_row_data())
    if not rows:
        return None
    cols = FIELDS.split(",")
    df = pd.DataFrame(rows, columns=cols)
    for c in ['open','high','low','close','preclose','volume','amount',
              'turn','pctChg','peTTM','pbMRQ','psTTM','pcfNcfTTM']:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    df['tradestatus'] = pd.to_numeric(df['tradestatus'], errors='coerce').fillna(1)
    df = df[df['tradestatus'] == 1].drop(columns=['tradestatus'])
    df['date'] = pd.to_datetime(df['date'])
    return df


def safe_login():
    """安全登录，失败重试"""
    for attempt in range(3):
        try:
            bs.login()
            return True
        except Exception as e:
            print(f"    login retry {attempt+1}: {e}")
            time.sleep(2)
    return False


def download_year(year, stocks):
    """下载单年全市场日线"""
    start, end = f"{year}-01-01", f"{year}-12-31"
    out = os.path.join(RAW_DIR, f"daily_{year}.parquet")
    if os.path.exists(out):
        print(f"  {year}: 已存在, 跳过")
        return True

    all_data = []
    ok_count, fail_count, batch_start = 0, 0, time.time()

    if not safe_login():
        print(f"  {year}: login失败")
        return False

    for i, s in enumerate(stocks):
        code = s["code"]
        try:
            df = query_one(code, start, end)
            if df is not None and len(df) > 0:
                all_data.append(df)
                ok_count += 1
            else:
                fail_count += 1
        except Exception as e:
            fail_count += 1
            # 远端断连则重新登录
            if "10054" in str(e) or "reset" in str(e).lower() or "Connection" in str(e):
                time.sleep(1)
                if not safe_login():
                    break

        # 每200只重新登录，释放连接
        if (i + 1) % BATCH_SIZE == 0:
            bs.logout()
            elapsed = time.time() - batch_start
            rate = BATCH_SIZE / elapsed if elapsed > 0 else 0
            eta = (len(stocks) - i - 1) / rate / 60 if rate > 0 else 0
            print(f"    {i+1}/{len(stocks)} ({rate:.1f}只/s, ETA {eta:.0f}min) ok={ok_count}")
            sys.stdout.flush()
            time.sleep(1)
            if not safe_login():
                break

        time.sleep(0.08)

    bs.logout()

    elapsed = time.time() - batch_start
    print(f"  {year}: ok={ok_count} fail={fail_count} {elapsed/60:.1f}min")

    if all_data:
        df = pd.concat(all_data, ignore_index=True)
        df.to_parquet(out, compression="lz4", index=False)
        mb = os.path.getsize(out) / 1024 / 1024
        print(f"  -> {out} ({mb:.1f}MB, {len(df)}行)")
        return True
    return False


def merge_all():
    """合并所有年份为一个全量文件"""
    import glob
    files = sorted(glob.glob(os.path.join(RAW_DIR, "daily_*.parquet")))
    if not files:
        print("无文件可合并"); return
    dfs = []
    for f in files:
        yr = os.path.basename(f).replace("daily_","").replace(".parquet","")
        df = pd.read_parquet(f)
        print(f"  {yr}: {len(df)}行")
        dfs.append(df)
    df_all = pd.concat(dfs, ignore_index=True)
    merged = os.path.join(DATA_DIR, "a_share_daily_all.parquet")
    df_all.to_parquet(merged, compression="lz4", index=False)
    mb = os.path.getsize(merged) / 1024 / 1024
    print(f"合并: {merged} ({mb:.1f}MB, {len(df_all)}行, {df_all['code'].nunique()}只)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int)
    parser.add_argument("--start", type=int, default=2005)
    parser.add_argument("--end", type=int, default=2026)
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()

    if args.merge:
        merge_all(); return

    t0 = time.time()
    print("获取股票列表...")
    stocks = get_all_stocks()
    print(f"共 {len(stocks)} 只沪深A股")

    # 保存列表
    pd.DataFrame(stocks).to_csv(os.path.join(META_DIR, "stock_list.csv"), index=False)

    years = [args.year] if args.year else list(range(args.start, args.end + 1))
    print(f"下载 {years[0]}-{years[-1]} 共 {len(years)} 年")
    print("=" * 60)

    ok = 0
    for yr in years:
        print(f"\n[{yr}]")
        if download_year(yr, stocks):
            ok += 1

    print(f"\n{'='*60}")
    print(f"完成: {ok}/{len(years)}年, {int((time.time()-t0)/60)}min")

    if ok > 0:
        print("\n合并...")
        merge_all()
    print("Done!")


if __name__ == "__main__":
    main()
