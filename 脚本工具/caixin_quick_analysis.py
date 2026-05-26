#!/usr/bin/env python3
"""财新新闻快速拉取+选股信号分析（无延迟版）"""
import requests, pandas as pd, time, os, re
from collections import Counter

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据")
os.makedirs(OUT_DIR, exist_ok=True)
HEADERS = {"user-agent": "Mozilla/5.0", "referer": "https://cxdata.caixin.com/index/newsTab?tab=latest"}

# === 快拉 ===
all_rows = []
for page in range(1, 200):
    try:
        r = requests.get("https://cxdata.caixin.com/api/dataplus/sjtPc/news",
                         params={"pageNum": str(page), "pageSize": "100", "showLabels": "true"},
                         headers=HEADERS, timeout=15)
        items = r.json().get("data", {}).get("data", [])
        if not items: break
        all_rows.extend(items)
        if page % 10 == 0: print(f"  页{page}: 累计{len(all_rows)}")
    except: break

df = pd.DataFrame(all_rows)
print(f"拉取完成: {len(df)} 条")

# === 日期 ===
dates = []
for u in df['url']:
    m = re.search(r'/(\d{4})-(\d{2})-(\d{2})/', str(u) if pd.notna(u) else '')
    dates.append(f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None)
df['date'] = pd.to_datetime(dates, errors='coerce')
df['year'] = df['date'].dt.year

# === 保存 ===
df.to_parquet(os.path.join(OUT_DIR, "caixin_news.parquet"), index=False)
df.to_csv(os.path.join(OUT_DIR, "caixin_news.csv"), index=False, encoding='utf-8-sig')

# ============ 选股信号分析 ============
print("\n" + "="*60)
print("财新新闻 · 选股信号提取")
print("="*60)

# 标签
print("\n【标签分布】")
for t, c in df['tag'].value_counts().head(12).items():
    print(f"  {t}: {c}")

# 时间
print(f"\n【时间覆盖】{df['date'].min().date()} ~ {df['date'].max().date()}")
for yr, cnt in df.groupby('year').size().items():
    print(f"  {int(yr)}年: {cnt}条")

# 行业信号
print("\n【行业/板块提及频次】(3年累计)")
sectors = {
    'AI/人工智能': ['人工智能', 'AI', '大模型', 'DeepSeek', 'ChatGPT', '算法', '智算'],
    '半导体/芯片': ['半导体', '芯片', '集成电路', '光刻', '先进制程', '中芯'],
    '新能源': ['新能源', '光伏', '风电', '储能', '锂电池', '宁德时代', '比亚迪', '电动汽车'],
    '医药/创新药': ['医药', '创新药', '生物制药', 'CXO', '药明', '恒瑞', 'PD-1'],
    '中药': ['中药', '中医药', '片仔癀', '同仁堂', '云南白药'],
    '白酒/食品': ['白酒', '茅台', '五粮液', '泸州老窖', '食品饮料'],
    '消费/内需': ['消费', '社零', '内需', '以旧换新', '补贴'],
    '银行/金融': ['银行', '商业银行', '降息', '降准', 'LPR', '存款利率'],
    '房地产': ['房地产', '楼市', '房价', '房企', '保交楼'],
    '基建/投资': ['基建', '专项债', '基础设施', '水利', '铁路'],
    '出口/贸易': ['出口', '关税', '贸易战', '供应链', '外贸'],
    '黄金/有色': ['黄金', '铜', '有色', '贵金属', '稀土'],
    '煤炭/钢铁': ['煤炭', '钢铁', '焦煤', '螺纹钢'],
    '国企改革': ['国企', '央企', '国资委', '混改', '重组'],
    '资本市场': ['IPO', '注册制', '退市', '分红', '回购', '市值管理'],
}

for name, kws in sectors.items():
    cnt = sum(df['summary'].fillna('').str.contains(kw, na=False).sum() for kw in kws)
    bar = "█" * (cnt // 20) if cnt > 0 else ""
    print(f"  {name:14s}: {cnt:5d} {bar}")

# 政策信号
print("\n【政策信号】")
for kw in ['降准', '降息', 'LPR', 'MLF', '逆回购', '货币政策', '财政政策',
           '减税降费', '专项债', '赤字率', '两会', '中央经济工作会议',
           '政治局会议', '国常会', '发改委', '证监会', '金融监管']:
    c = df['summary'].fillna('').str.contains(kw, na=False).sum()
    if c > 20: print(f"  {kw}: {c}次")

# 高频词
print("\n【2025-2026高频主题词】")
df2 = df[df['year'] >= 2025]
txt = ' '.join(df2['summary'].fillna(''))
words = re.findall(r'[一-鿿]{3,8}', txt)
stop = {'日报道','日消息','来源财','记者','编辑','相关报道','及其','以及','进行',
        '通过','对于','根据','目前','其中','他们','我们','自己','什么','没有',
        '可以','已经','还将','将','这是','不是','报道记者','月日','财新网','责任编辑'}
wc = Counter(w for w in words if w not in stop)
for w, c in wc.most_common(35):
    print(f"  {w}: {c}")

# 样本
print("\n【最新15条标题/摘要】")
for _, r in df.head(15).iterrows():
    d = r['date'].strftime('%m-%d') if pd.notna(r['date']) else '??'
    s = str(r['summary'])[:130]
    print(f"  [{d}] [{r['tag']}] {s}")

print("\n分析完成。")
