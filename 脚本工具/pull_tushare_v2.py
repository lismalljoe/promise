#!/usr/bin/env python3
"""
Promise Tushare v2 — 全市场日线+换手率+PE+主力资金
===================================================
合并 daily + daily_basic → 完整日线
断点续传：已有年份跳过

用法: python3 -u pull_tushare_v2.py --start 2010 --end 2026
"""
import argparse, os, sys, time
import pandas as pd
import tushare as ts

TOKEN = os.getenv("TUSHARE_TOKEN", "")
if not TOKEN:
    raise RuntimeError("请设置环境变量 TUSHARE_TOKEN")
pro = ts.pro_api(TOKEN)

OUT = "D:/PromiseDB/tushare"
os.makedirs(OUT, exist_ok=True)
os.makedirs(f"{OUT}/daily", exist_ok=True)
os.makedirs(f"{OUT}/moneyflow", exist_ok=True)

BATCH = 180  # 每180只休息一下，Tushare限200/min


def get_stocks(year):
    """获取指定年份存在/已上市的股票"""
    # 用stock_basic的list_date过滤
    df = pro.stock_basic(exchange='', list_status='L',
                         fields='ts_code,symbol,name,list_date')
    # 该年之前上市的
    cutoff = f"{year}1231"
    return df[df['list_date'] <= cutoff]['ts_code'].tolist()


def pull_year(year, data_type="daily"):
    """拉取单年数据 daily+daily_basic合并 或 moneyflow"""
    if data_type == "moneyflow":
        fout = f"{OUT}/moneyflow/mf_{year}.parquet"
    else:
        fout = f"{OUT}/daily/daily_{year}.parquet"

    if os.path.exists(fout):
        print(f"  {year}: 已存在，跳过")
        return

    codes = get_stocks(year)
    print(f"  {year}: {len(codes)}只")

    t0 = time.time()
    all_rows = []
    ok = 0

    for i, ts_code in enumerate(codes):
        try:
            if data_type == "daily":
                df = pro.daily(ts_code=ts_code, start_date=f"{year}0101", end_date=f"{year}1231")
                if df is not None and len(df) > 0:
                    # 合并 daily_basic(换手率/PE/PB/市值)
                    try:
                        basic = pro.daily_basic(ts_code=ts_code,
                            start_date=f"{year}0101", end_date=f"{year}1231",
                            fields='ts_code,trade_date,turnover_rate,pe,pb,total_mv,circ_mv')
                        if basic is not None and len(basic) > 0:
                            df = df.merge(basic, on=['ts_code','trade_date'], how='left')
                    except:
                        pass
                    all_rows.append(df)
                    ok += 1
            else:  # moneyflow
                df = pro.moneyflow(ts_code=ts_code, start_date=f"{year}0101", end_date=f"{year}1231")
                if df is not None and len(df) > 0:
                    all_rows.append(df)
                    ok += 1
        except Exception:
            time.sleep(0.5)

        if (i + 1) % BATCH == 0:
            elapsed = time.time() - t0
            print(f"    {i+1}/{len(codes)} ok={ok} ({elapsed/60:.0f}min)")
            time.sleep(1.5)

    if all_rows:
        df = pd.concat(all_rows, ignore_index=True)
        df.to_parquet(fout, compression="lz4", index=False)
        mb = os.path.getsize(fout) / 1024 / 1024
        print(f"  -> {fout} ({mb:.0f}MB, {len(df):,}行)")
    else:
        print(f"  -> 无数据")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=int, default=2010)
    parser.add_argument("--end", type=int, default=2026)
    parser.add_argument("--type", default="daily", choices=["daily","moneyflow","both"])
    args = parser.parse_args()

    for yr in range(args.start, args.end + 1):
        print(f"\n[{yr}]")
        if args.type in ("daily", "both"):
            pull_year(yr, "daily")
        if args.type in ("moneyflow", "both"):
            pull_year(yr, "moneyflow")

    print("\n完成!")


if __name__ == "__main__":
    main()
