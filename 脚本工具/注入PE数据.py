#!/usr/bin/env python3
"""用akshare拉指数PE数据，注入到年份JSON的ETF K线中"""
import json, os, sys
import urllib.request

DATA_DIR = "D:/project/A股投资/回测数据/v4.0"

# ETF -> 跟踪指数映射
ETF_INDEX_MAP = {
    "510050": "上证50", "510300": "沪深300", "510500": "中证500",
    "512100": "中证1000", "159915": "创业板指", "159919": "沪深300",
    "512660": "中证军工", "512690": "中证酒", "512880": "证券公司",
    "512010": "中证医药", "512800": "中证银行",
    "510880": "红利指数", "513100": "纳斯达克100", "518880": "黄金",
}

# Pull PE data via Sina (more reliable than akshare for batch)
def pull_index_pe_sina(index_name):
    """Pull index PE from Sina finance"""
    # This is a simplified approach - use akshare stock_index_pe_lg
    import akshare as ak
    try:
        df = ak.stock_index_pe_lg(symbol=index_name)
        if df is not None and len(df) > 0:
            result = {}
            for _, row in df.iterrows():
                date_str = str(row['日期']).replace('-', '')
                if len(date_str) == 8:
                    pe_val = row.get('滚动市盈率', None)
                    if pe_val and float(pe_val) > 0:
                        result[date_str] = float(pe_val)
            return result
    except:
        pass
    return {}

def main():
    print("Pulling index PE data...")
    all_pe = {}
    for name in set(ETF_INDEX_MAP.values()):
        print(f"  Pulling {name} PE...", end=" ")
        pe_data = pull_index_pe_sina(name)
        all_pe[name] = pe_data
        print(f"{len(pe_data)} records")

    # Inject PE into year files
    for year_file in sorted(os.listdir(DATA_DIR)):
        if not year_file.startswith("year_") or not year_file.endswith(".json"):
            continue
        year = year_file.replace("year_", "").replace(".json", "")
        filepath = os.path.join(DATA_DIR, year_file)

        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)

        injected = 0
        for code, bars in data["etfs"].items():
            if code not in ETF_INDEX_MAP:
                continue
            index_name = ETF_INDEX_MAP[code]
            pe_map = all_pe.get(index_name, {})
            if not pe_map:
                continue

            for bar in bars:
                date = bar.get("date", "")
                # Try both YYYYMMDD and YYYY-MM-DD formats
                date_key = date.replace('-', '')
                if date_key in pe_map:
                    bar["pe"] = pe_map[date_key]
                    injected += 1
                elif date in pe_map:
                    bar["pe"] = pe_map[date]
                    injected += 1

        if injected > 0:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
            print(f"  {year}: injected {injected} PE values")

    print("PE injection complete")

if __name__ == '__main__':
    main()
