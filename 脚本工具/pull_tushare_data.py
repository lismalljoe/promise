#!/usr/bin/env python3
"""
Promise Tushare数据拉取脚本
============================
拉取全市场A股日线 + 个股主力资金流向
日线(daily): 免费，1990年起
主力资金(moneyflow): ¥200/年，2010年起

用法:
  python3 -u pull_tushare_data.py --year 2024              # 单年
  python3 -u pull_tushare_data.py --start 2010 --end 2026  # 全量
  python3 -u pull_tushare_data.py --incremental             # 增量更新

输出: 数据/A股全市场日线/tushare/daily_{year}.parquet
                   /moneyflow_{year}.parquet
"""
import argparse, os, sys, time
import pandas as pd
import tushare as ts

TOKEN = os.getenv("TUSHARE_TOKEN", "")
if not TOKEN:
    raise RuntimeError("请设置环境变量 TUSHARE_TOKEN")
pro = ts.pro_api(TOKEN)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据", "A股全市场日线", "tushare")
os.makedirs(DATA_DIR, exist_ok=True)

CALLS_PER_MIN = 180  # 留余量，Tushare限200次/分


def get_stock_list():
    """获取全A股列表"""
    df = pro.stock_basic(exchange='', list_status='L',
                         fields='ts_code,symbol,name,area,industry,list_date')
    return df


def pull_daily_year(year, stock_codes):
    """拉取单年全市场日线"""
    out = os.path.join(DATA_DIR, f"daily_{year}.parquet")
    if os.path.exists(out):
        print(f"  daily_{year}: 已存在，跳过")
        return

    start = f"{year}0101"
    end = f"{year}1231"
    all_data = []
    ok, fail = 0, 0
    t0 = time.time()

    for i, ts_code in enumerate(stock_codes):
        try:
            df = pro.daily(ts_code=ts_code, start_date=start, end_date=end)
            if df is not None and len(df) > 0:
                all_data.append(df)
                ok += 1
            else:
                fail += 1
        except Exception:
            fail += 1
            time.sleep(0.5)

        if (i + 1) % CALLS_PER_MIN == 0:
            elapsed = time.time() - t0
            print(f"    daily {year}: {i+1}/{len(stock_codes)} ok={ok} fail={fail} ({elapsed/60:.0f}min)")
            time.sleep(1)

    if all_data:
        df = pd.concat(all_data, ignore_index=True)
        df.to_parquet(out, compression="lz4", index=False)
        mb = os.path.getsize(out) / 1024 / 1024
        print(f"  daily_{year}: ok={ok} fail={fail} {mb:.1f}MB")
    else:
        print(f"  daily_{year}: 无数据")


def pull_moneyflow_year(year, stock_codes):
    """拉取单年全市场主力资金"""
    out = os.path.join(DATA_DIR, f"moneyflow_{year}.parquet")
    if os.path.exists(out):
        print(f"  moneyflow_{year}: 已存在，跳过")
        return

    start = f"{year}0101"
    end = f"{year}1231"
    all_data = []
    ok, fail = 0, 0
    t0 = time.time()

    for i, ts_code in enumerate(stock_codes):
        try:
            df = pro.moneyflow(ts_code=ts_code, start_date=start, end_date=end)
            if df is not None and len(df) > 0:
                all_data.append(df)
                ok += 1
            else:
                fail += 1
        except Exception:
            fail += 1
            time.sleep(0.5)

        if (i + 1) % CALLS_PER_MIN == 0:
            elapsed = time.time() - t0
            print(f"    mf {year}: {i+1}/{len(stock_codes)} ok={ok} fail={fail} ({elapsed/60:.0f}min)")
            time.sleep(1)

    if all_data:
        df = pd.concat(all_data, ignore_index=True)
        df.to_parquet(out, compression="lz4", index=False)
        mb = os.path.getsize(out) / 1024 / 1024
        print(f"  moneyflow_{year}: ok={ok} fail={fail} {mb:.1f}MB")
    else:
        print(f"  moneyflow_{year}: 无数据")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int)
    parser.add_argument("--start", type=int, default=2010)
    parser.add_argument("--end", type=int, default=2026)
    parser.add_argument("--type", type=str, default="both",
                       choices=["daily", "moneyflow", "both"])
    args = parser.parse_args()

    print("获取股票列表...")
    stocks = get_stock_list()
    codes = stocks['ts_code'].tolist()
    print(f"共 {len(codes)} 只")

    years = [args.year] if args.year else list(range(args.start, args.end + 1))

    for yr in years:
        print(f"\n[{yr}]")
        if args.type in ("daily", "both"):
            pull_daily_year(yr, codes)
        if args.type in ("moneyflow", "both"):
            pull_moneyflow_year(yr, codes)

    print("\n完成!")


if __name__ == "__main__":
    main()
