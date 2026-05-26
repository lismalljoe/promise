#!/usr/bin/env python3
"""
R2 数据基础设施 — daily_basic 全量拉取（2012-2025）
=====================================================
策略：按交易日逐日拉取全市场数据，断点续传。
预计：~3400次API调用，约20-30分钟。
"""
import os, sys, time, json
import pandas as pd
import tushare as ts

TOKEN = os.getenv("TUSHARE_TOKEN", "")
if not TOKEN:
    raise RuntimeError("请设置环境变量 TUSHARE_TOKEN")
pro = ts.pro_api(TOKEN)

OUT_DIR = r"D:\project\A股投资\数据\A股全市场日线"
CHECKPOINT = os.path.join(OUT_DIR, "daily_basic_checkpoint.json")
PARQUET_PATH = os.path.join(OUT_DIR, "daily_basic_2012_2025.parquet")

FIELDS = 'ts_code,trade_date,pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,total_mv,circ_mv'
SLEEP = 0.35  # seconds between calls (~170 calls/min, safe margin)

os.makedirs(OUT_DIR, exist_ok=True)

def load_checkpoint():
    if os.path.exists(CHECKPOINT):
        with open(CHECKPOINT, 'r') as f:
            return json.load(f)
    return {"done_dates": [], "total_rows": 0, "last_date": None}

def save_checkpoint(state):
    with open(CHECKPOINT, 'w') as f:
        json.dump(state, f)

def get_trading_days():
    """Get all trading days 2012-2025 from SSE calendar"""
    df = pro.trade_cal(exchange='SSE', start_date='20120101', end_date='20251231')
    trading = df[df['is_open'] == 1]['cal_date'].tolist()
    return sorted(trading)

def main():
    state = load_checkpoint()
    done = set(state["done_dates"])
    all_trading_days = get_trading_days()

    remaining = [d for d in all_trading_days if d not in done]

    print(f"Total trading days: {len(all_trading_days)}")
    print(f"Already done: {len(done)}")
    print(f"Remaining: {len(remaining)}")
    print(f"Existing rows: {state['total_rows']}")
    print(f"Target file: {PARQUET_PATH}")
    print()

    if not remaining:
        print("All trading days already pulled. Exiting.")
        return

    # Load existing parquet if available
    if os.path.exists(PARQUET_PATH):
        all_data = pd.read_parquet(PARQUET_PATH)
        print(f"Loaded existing file: {len(all_data)} rows")
    else:
        all_data = pd.DataFrame()

    start_time = time.time()
    errors = 0
    max_consecutive_errors = 10

    for i, date in enumerate(remaining):
        try:
            df = pro.daily_basic(trade_date=date, limit=10000, fields=FIELDS)
            n = len(df)

            if n > 0:
                all_data = pd.concat([all_data, df], ignore_index=True)
                state["total_rows"] = len(all_data)

            state["done_dates"].append(date)
            state["last_date"] = date

            # Checkpoint every 50 days
            if (i + 1) % 50 == 0:
                all_data.to_parquet(PARQUET_PATH, compression='snappy', index=False)
                save_checkpoint(state)
                elapsed = time.time() - start_time
                rate = (i + 1) / elapsed * 60
                eta = (len(remaining) - i - 1) / rate
                print(f"[{i+1}/{len(remaining)}] {date}: {n} rows | "
                      f"Total: {state['total_rows']:,} | "
                      f"Rate: {rate:.0f} calls/min | ETA: {eta:.1f} min")

            errors = 0
            time.sleep(SLEEP)

        except Exception as e:
            errors += 1
            print(f"[{i+1}/{len(remaining)}] {date}: ERROR - {e}")
            if errors >= max_consecutive_errors:
                print(f"Too many consecutive errors ({errors}). Saving and exiting.")
                break
            time.sleep(2)  # longer sleep on error

    # Final save
    all_data.to_parquet(PARQUET_PATH, compression='snappy', index=False)
    save_checkpoint(state)

    elapsed = time.time() - start_time
    print(f"\n{'='*60}")
    print(f"COMPLETE (or checkpointed)")
    print(f"Total rows: {state['total_rows']:,}")
    print(f"Dates covered: {len(state['done_dates'])}")
    print(f"Time elapsed: {elapsed/60:.1f} min")
    print(f"File: {PARQUET_PATH}")

    # Quick stats
    if len(all_data) > 0:
        print(f"\nField coverage:")
        for col in ['pe', 'pe_ttm', 'pb', 'ps', 'ps_ttm', 'dv_ratio', 'dv_ttm', 'total_mv', 'circ_mv']:
            if col in all_data.columns:
                pct = all_data[col].notna().sum() / len(all_data) * 100
                print(f"  {col}: {pct:.1f}%")

if __name__ == '__main__':
    main()
