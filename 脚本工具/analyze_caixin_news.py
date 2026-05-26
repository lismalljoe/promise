#!/usr/bin/env python3
"""
财新新闻拉取+选股信号提取（精简版：摘要即可，不抓全文）
"""
import requests, pandas as pd, time, os, re, json
from datetime import datetime
from collections import Counter

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据")
os.makedirs(OUT_DIR, exist_ok=True)

HEADERS = {
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "referer": "https://cxdata.caixin.com/index/newsTab?tab=latest",
}

print("="*60)
print("Promise · 财新新闻拉取+选股信号分析")
print(f"开始: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print("="*60)

# === 拉取全部摘要 ===
all_rows = []
base_url = "https://cxdata.caixin.com/api/dataplus/sjtPc/news"
for page in range(1, 600):
    params = {"pageNum": str(page), "pageSize": "100", "showLabels": "true"}
    try:
        r = requests.get(base_url, params=params, headers=HEADERS, timeout=30)
        data = r.json()
        items = data.get("data", {}).get("data", [])
        if not items:
            print(f"第{page}页空，停止。共{len(all_rows)}条")
            break
        all_rows.extend(items)
        if page % 20 == 0:
            print(f"  第{page}页: 累计{len(all_rows)}条")
        time.sleep(0.5)
    except Exception as e:
        print(f"第{page}页失败: {e}")
        break

df = pd.DataFrame(all_rows)
print(f"\n总计拉取: {len(df)} 条")

# 先保存原始数据（避免后续崩溃丢失）
raw_path = os.path.join(OUT_DIR, "caixin_news_raw.parquet")
df.to_parquet(raw_path, index=False)

# === 提取日期 ===
dates = []
for url in df['url']:
    url_str = str(url) if pd.notna(url) else ''
    m = re.search(r'/(\d{4})-(\d{2})-(\d{2})/', url_str)
    dates.append(f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None)
df['date'] = pd.to_datetime(dates, errors='coerce')
df['year'] = df['date'].dt.year
df['month'] = df['date'].dt.month

# === 保存 ===
summary_path = os.path.join(OUT_DIR, "caixin_news_summary.parquet")
csv_path = os.path.join(OUT_DIR, "caixin_news_summary.csv")
df.to_parquet(summary_path, index=False)
df.to_csv(csv_path, index=False, encoding='utf-8-sig')
print(f"已保存: {summary_path}")

# ================================================================
# 分析：提取选股相关信号
# ================================================================
print("\n" + "="*60)
print("选股信号分析")
print("="*60)

# 1. 标签分布
print("\n### 新闻标签分布")
tag_counts = df['tag'].value_counts()
for tag, cnt in tag_counts.head(15).items():
    print(f"  {tag}: {cnt}")

# 2. 时间覆盖
print(f"\n### 时间覆盖")
print(f"  最早: {df['date'].min().date()}")
print(f"  最晚: {df['date'].max().date()}")
print(f"  有日期: {df['date'].notna().sum()}/{len(df)}")

print(f"\n### 按年分布")
for yr, cnt in df.groupby('year').size().items():
    print(f"  {int(yr)}年: {cnt}条")

# 3. 关键词提取 - 行业/板块
print(f"\n### 行业关键词频次")
sectors = {
    '白酒': ['白酒', '茅台', '五粮液', '泸州老窖', '洋河', '汾酒'],
    '新能源': ['新能源', '光伏', '风电', '储能', '锂电池', '锂电', '宁德时代', '比亚迪'],
    '半导体': ['半导体', '芯片', '集成电路', '中芯国际', '光刻'],
    '医药': ['医药', '创新药', '生物制药', 'CXO', '药明', '恒瑞'],
    '银行': ['银行', '商业银行', '信贷', '不良贷款', '存款利率'],
    '房地产': ['房地产', '楼市', '房价', '房企', '开发商'],
    '消费': ['消费', '社零', '零售', '电商', '拼多多', '美团'],
    'AI/科技': ['人工智能', 'AI', '大模型', 'ChatGPT', 'DeepSeek', '算法'],
    '汽车': ['汽车', '新能源车', '电动车', '智能驾驶', '自动驾驶'],
    '基建': ['基建', '基础设施', '铁路', '公路', '水利'],
    '煤炭/钢铁': ['煤炭', '钢铁', '焦煤', '螺纹钢'],
    '黄金/有色': ['黄金', '铜', '有色金属', '贵金属'],
    '出口/贸易': ['出口', '外贸', '关税', '贸易战', '供应链'],
    '政策/宏观': ['降准', '降息', '央行', '财政', '赤字', '专项债', 'GDP', 'PMI'],
    '中药': ['中药', '中医药', '片仔癀', '同仁堂'],
}

sector_hits = {}
for sector, keywords in sectors.items():
    count = 0
    for kw in keywords:
        count += df['summary'].str.contains(kw, na=False).sum()
    sector_hits[sector] = count

for sector, cnt in sorted(sector_hits.items(), key=lambda x: x[1], reverse=True):
    bar = "█" * min(int(cnt/50), 50)
    print(f"  {sector:12s}: {cnt:5d} {bar}")

# 4. 提取政策信号
print(f"\n### 政策信号关键词")
policy_kw = ['降准', '降息', 'LPR', 'MLF', '逆回购', '央行', '货币政策', '财政政策',
             '减税', '专项债', '赤字率', '两会', '中央经济工作会议', '政治局会议',
             '国常会', '发改委', '证监会', '银保监', '金融监管']
for kw in policy_kw:
    cnt = df['summary'].str.contains(kw, na=False).sum()
    if cnt > 10:
        print(f"  {kw}: {cnt}次")

# 5. 选股启发：高密度主题
print(f"\n### 2025-2026年高频主题（可能预示投资方向）")
df_recent = df[df['year'] >= 2025]
all_text = ' '.join(df_recent['summary'].dropna().tolist())

# 提取2-4字中文词组
phrases = re.findall(r'[一-鿿]{3,8}', all_text)
phrase_freq = Counter(phrases)
stop_phrases = {'日报道', '日消息', '来源财', '记者', '编辑', '相关报道', '及其', '以及',
                '并且', '进行', '通过', '对于', '根据', '目前', '其中', '他们', '我们',
                '自己', '什么', '没有', '可以', '已经', '还将', '将', '这是', '不是',
                '报道记者', '月日', '财新网', '责任编辑', '本文', '作者'}
filtered = [(w, c) for w, c in phrase_freq.most_common(200) if w not in stop_phrases]

for word, cnt in filtered[:40]:
    print(f"  {word}: {cnt}")

# 6. 看几张样本
print(f"\n### 最新10条新闻样本")
for _, row in df.head(10).iterrows():
    date_str = row['date'].strftime('%Y-%m-%d') if pd.notna(row['date']) else '无日期'
    summary = str(row['summary'])[:120]
    print(f"  [{date_str}] [{row['tag']}] {summary}")

print(f"\n===== 分析完成 =====")
