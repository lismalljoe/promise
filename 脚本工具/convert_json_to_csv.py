"""MCP日线JSON → CSV转换器"""
import json, sys, os

DATA_DIR = r"C:\Users\Administrator\Desktop\A股投资\回测数据"

def convert_json_to_csv(json_path, append=True):
    """读取MCP返回的JSON文件，追加到ETF的CSV文件"""
    with open(json_path, 'r', encoding='utf-8') as f:
        raw = f.read()

    # 提取JSON数组
    start = raw.find('[')
    end = raw.rfind(']') + 1
    if start == -1 or end == 0:
        print(f"ERROR: No JSON array found in {json_path}")
        return

    data = json.loads(raw[start:end])
    if not data:
        print(f"ERROR: Empty data in {json_path}")
        return

    code = data[0].get('code', 'unknown')
    csv_path = os.path.join(DATA_DIR, f"{code}.csv")

    exists = os.path.exists(csv_path)
    count = 0
    seen_dates = set()

    if exists:
        with open(csv_path, 'r') as f:
            for line in f:
                if ',' in line:
                    seen_dates.add(line.split(',')[0])

    with open(csv_path, 'a', encoding='utf-8') as f:
        if not exists:
            f.write('date,open,high,low,close,volume\n')
        for d in data:
            if d['date'] in seen_dates:
                continue
            f.write(f"{d['date']},{d['open']},{d['high']},{d['low']},{d['close']},{d['volume']}\n")
            count += 1

    dates = sorted([d['date'] for d in data])
    print(f"OK {code}: {count} new rows ({dates[0]} → {dates[-1]}) → {csv_path}")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python convert.py <json_file> [json_file2 ...]")
        sys.exit(1)
    for path in sys.argv[1:]:
        convert_json_to_csv(path)
