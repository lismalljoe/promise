#!/usr/bin/env python3
"""
拉取财新网新闻（2023-2026）via Tushare major_news API
输出: 数据/caixin_news_2023_2026.parquet + csv
"""
import time, os, sys
import pandas as pd
import tushare as ts

TOKEN = os.getenv("TUSHARE_TOKEN", "")
if not TOKEN:
    raise RuntimeError("请设置环境变量 TUSHARE_TOKEN")
pro = ts.pro_api(TOKEN)

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据")
os.makedirs(OUT_DIR, exist_ok=True)

def pull_month(src, year, month):
    """拉取单月新闻，返回DataFrame"""
    start = f"{year}-{month:02d}-01 00:00:00"
    # 计算月末
    if month == 12:
        end = f"{year+1}-01-01 00:00:00"
    else:
        end = f"{year}-{month+1:02d}-01 00:00:00"

    try:
        df = pro.major_news(
            src=src,
            start_date=start,
            end_date=end,
            fields='title,content,pub_time,src'
        )
        if df is not None and len(df) > 0:
            return df
    except Exception as e:
        print(f"  [{year}-{month:02d}] 错误: {e}")
    return pd.DataFrame()

def main():
    all_dfs = []
    total = 0

    for year in [2023, 2024, 2025, 2026]:
        for month in range(1, 13):
            # 2026年只拉到5月
            if year == 2026 and month > 5:
                break

            print(f"拉取 {year}-{month:02d}...", end=" ", flush=True)
            df = pull_month("财新网", year, month)
            count = len(df) if df is not None else 0
            total += count
            print(f"{count}条 (累计{total})")

            if df is not None and len(df) > 0:
                all_dfs.append(df)

            # Tushare限流: 200次/分钟，保守每2秒一次
            time.sleep(1.5)

    if not all_dfs:
        print("没有拉到任何数据！")
        return

    result = pd.concat(all_dfs, ignore_index=True)
    result = result.drop_duplicates(subset=['title', 'pub_time'])
    result = result.sort_values('pub_time', ascending=False)
    result = result.reset_index(drop=True)

    print(f"\n总计: {len(result)} 条新闻（去重后）")
    print(f"时间范围: {result['pub_time'].min()} ~ {result['pub_time'].max()}")

    # 保存
    parquet_path = os.path.join(OUT_DIR, "caixin_news_2023_2026.parquet")
    csv_path = os.path.join(OUT_DIR, "caixin_news_2023_2026.csv")
    result.to_parquet(parquet_path, index=False)
    result.to_csv(csv_path, index=False, encoding='utf-8-sig')
    print(f"已保存: {parquet_path}")
    print(f"已保存: {csv_path}")

    # 按年统计
    print("\n=== 按年统计 ===")
    result['year'] = pd.to_datetime(result['pub_time']).dt.year
    print(result.groupby('year').size())

if __name__ == "__main__":
    main()
