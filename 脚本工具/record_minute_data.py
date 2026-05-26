#!/usr/bin/env python3
"""
Promise 分钟数据每日录制
======================
每天盘后运行，拉取全市场5分钟线，存入 PromiseDB
首次运行会下载近5天数据，后续每天增量追加

用法: python3 record_minute_data.py              # 增量更新
      python3 record_minute_data.py --date 20260522  # 指定日期
"""
import argparse, os, sys, time
import pandas as pd
import baostock as bs

DB_DIR = "D:/PromiseDB/baostock/minute"
os.makedirs(DB_DIR, exist_ok=True)

FREQ = "5"  # 5分钟线


def get_stocks():
    """获取全A股列表"""
    bs.login()
    rs = bs.query_stock_basic()
    stocks = []
    while (rs.error_code == '0') & rs.next():
        row = rs.get_row_data()
        if row[4] == "1" and row[5] == "1":  # type=股票, status=正常
            stocks.append({"code": row[0], "name": row[1]})
    bs.logout()
    return stocks


def pull_date(stocks, date_str):
    """拉取指定日期全市场5分钟线"""
    out = os.path.join(DB_DIR, f"min5_{date_str}.parquet")
    if os.path.exists(out):
        return len(pd.read_parquet(out))

    bs.login()
    all_data = []
    for s in stocks:
        try:
            rs = bs.query_history_k_data_plus(
                s["code"], "date,time,code,open,high,low,close,volume,amount",
                start_date=date_str, end_date=date_str,
                frequency=FREQ, adjustflag="2"
            )
            rows = []
            while (rs.error_code == '0') & rs.next():
                rows.append(rs.get_row_data())
            if rows:
                cols = ["date","time","code","open","high","low","close","volume","amount"]
                df = pd.DataFrame(rows, columns=cols)
                for c in ["open","high","low","close","volume","amount"]:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
                all_data.append(df)
        except Exception:
            pass
    bs.logout()

    if all_data:
        df = pd.concat(all_data, ignore_index=True)
        df.to_parquet(out, compression="lz4", index=False)
        return len(df)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=str, help="指定日期 YYYYMMDD")
    args = parser.parse_args()

    print("获取股票列表...")
    stocks = get_stocks()
    print(f"共 {len(stocks)} 只")

    if args.date:
        dates = [args.date]
    else:
        # 近5个交易日
        import datetime
        today = datetime.date.today()
        dates = []
        d = today
        while len(dates) < 5:
            if d.weekday() < 5:  # 周一到周五
                dates.append(d.strftime("%Y-%m-%d"))
            d -= datetime.timedelta(days=1)
        dates.reverse()

    for d in dates:
        print(f"  {d}...", end=" ", flush=True)
        n = pull_date(stocks, d)
        print(f"{n}条")


if __name__ == "__main__":
    main()
