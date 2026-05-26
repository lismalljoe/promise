#!/usr/bin/env python3
"""
拉取财新网新闻全量数据（via cxdata.caixin.com API）
包含：分页拉取全部历史 + 逐篇抓全文 + 统计分析
"""
import requests
import pandas as pd
import time, os, re, json
from datetime import datetime
from collections import Counter

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "数据")
os.makedirs(OUT_DIR, exist_ok=True)

HEADERS = {
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "referer": "https://cxdata.caixin.com/index/newsTab?tab=latest",
}

# ============================================================
# 第1步：分页拉取所有摘要数据
# ============================================================
def fetch_all_pages(max_pages=500):
    """遍历分页，拉取全部历史新闻摘要"""
    all_rows = []
    base_url = "https://cxdata.caixin.com/api/dataplus/sjtPc/news"

    for page in range(1, max_pages + 1):
        params = {"pageNum": str(page), "pageSize": "100", "showLabels": "true"}
        try:
            r = requests.get(base_url, params=params, headers=HEADERS, timeout=30)
            data = r.json()
            items = data.get("data", {}).get("data", [])
            if not items:
                print(f"第{page}页为空，停止分页。")
                break
            all_rows.extend(items)
            print(f"第{page}页: {len(items)}条 (累计{len(all_rows)})")

            if len(items) < 100:
                print("最后一页已取完。")
                break

            time.sleep(0.8)  # 礼貌性延迟
        except Exception as e:
            print(f"第{page}页失败: {e}")
            break

    df = pd.DataFrame(all_rows)
    return df

# ============================================================
# 第2步：逐篇抓取全文
# ============================================================
def fetch_article_content(url):
    """从财新database页面抓取文章全文"""
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        r.encoding = 'utf-8'
        html = r.text

        # 尝试从页面提取正文
        # 财新database页面结构可能有变化，尝试多种模式
        patterns = [
            r'<div[^>]*class="[^"]*content[^"]*"[^>]*>(.*?)</div>',
            r'<article[^>]*>(.*?)</article>',
            r'<div[^>]*class="[^"]*article[^"]*"[^>]*>(.*?)</div>',
        ]
        for p in patterns:
            m = re.search(p, html, re.DOTALL)
            if m:
                text = re.sub(r'<[^>]+>', '', m.group(1))
                text = re.sub(r'\s+', ' ', text).strip()
                if len(text) > 100:
                    return text[:5000]  # 限制长度

        # 取title
        title_m = re.search(r'<title>(.*?)</title>', html)
        if title_m:
            return f"[仅标题] {title_m.group(1).strip()}"

        return None
    except Exception as e:
        return None

def enrich_with_content(df, sample_only=False):
    """为DataFrame添加全文内容列"""
    contents = []
    urls = df['url'].tolist()

    if sample_only:
        # 只抓前20篇作为样本
        urls = urls[:20]
        print(f"样本模式：仅抓取前{len(urls)}篇全文")

    for i, url in enumerate(urls):
        if i % 50 == 0:
            print(f"  抓全文进度: {i}/{len(urls)}")
        content = fetch_article_content(url)
        contents.append(content)
        if not sample_only and i < len(urls):
            time.sleep(0.3)

    if sample_only:
        # 补齐其余为None
        contents += [None] * (len(df) - len(contents))

    return contents

# ============================================================
# 第3步：分析
# ============================================================
def analyze(df):
    """分析新闻数据"""
    print("\n" + "="*60)
    print("财新新闻数据分析报告")
    print("="*60)

    total = len(df)

    # 标签分布
    print(f"\n### 基本信息")
    print(f"总新闻数: {total}")
    print(f"标签类型数: {df['tag'].nunique()}")

    print(f"\n### 标签分布")
    tag_counts = df['tag'].value_counts()
    for tag, cnt in tag_counts.head(20).items():
        bar = "█" * int(cnt / tag_counts.max() * 30)
        print(f"  {tag:20s}: {cnt:5d} ({cnt/total*100:4.1f}%) {bar}")

    # 从URL提取日期
    urls = df['url'].tolist()
    dates = []
    for url in urls:
        m = re.search(r'/(\d{4})-(\d{2})-(\d{2})/', url)
        if m:
            dates.append(f"{m.group(1)}-{m.group(2)}-{m.group(3)}")
        else:
            dates.append(None)

    df['date'] = pd.to_datetime(dates, errors='coerce')
    df['year'] = df['date'].dt.year
    df['month'] = df['date'].dt.month

    print(f"\n### 时间覆盖")
    print(f"最早: {df['date'].min()}")
    print(f"最晚: {df['date'].max()}")
    valid_dates = df['date'].notna().sum()
    print(f"有日期URL: {valid_dates}/{total} ({valid_dates/total*100:.1f}%)")

    print(f"\n### 按年统计")
    year_counts = df.groupby('year').size()
    for yr, cnt in year_counts.items():
        bar = "█" * int(cnt / year_counts.max() * 40)
        print(f"  {int(yr)}: {cnt:5d} {bar}")

    print(f"\n### 按月统计 (2026年)")
    df26 = df[df['year'] == 2026]
    if len(df26) > 0:
        month_counts = df26.groupby('month').size()
        for mo, cnt in month_counts.items():
            print(f"  {int(mo)}月: {cnt:4d}")

    # 关键词热词分析
    print(f"\n### 高频关键词 (summary字段)")
    all_text = ' '.join(df['summary'].dropna().tolist())
    # 简单中文分词：按2-4字切分统计
    words = []
    for txt in df['summary'].dropna():
        # 提取中文字符
        chinese_only = re.findall(r'[一-鿿]{2,6}', txt)
        words.extend(chinese_only)

    word_freq = Counter(words).most_common(60)
    # 过滤停用词
    stop_words = {'日报道', '日消息', '月日', '来源财新', '记者', '编辑', '相关', '一个', '这个',
                  '及其', '以及', '并且', '进行', '通过', '对于', '根据', '目前', '其中',
                  '他们', '我们', '自己', '什么', '没有', '可以', '已经', '还将', '将',
                  '这是', '不是', '记者', '报道'}
    filtered = [(w, c) for w, c in word_freq if w not in stop_words]

    for word, cnt in filtered[:30]:
        print(f"  {word}: {cnt}")

    return df

# ============================================================
# 主流程
# ============================================================
def main():
    print("="*60)
    print("Promise · 财新新闻全量拉取+分析")
    print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*60)

    # Step 1: 拉取全部摘要
    print("\n>>> 第1步：分页拉取全部摘要...")
    df = fetch_all_pages(max_pages=500)
    print(f"\n摘要总计: {len(df)} 条")

    # 处理列名
    if 'tag' in df.columns:
        df = df.rename(columns={col: col.lower() for col in df.columns})
    needed_cols = [c for c in ['tag', 'summary', 'url'] if c in df.columns]
    df = df[needed_cols]

    # Step 2: 保存摘要
    summary_path = os.path.join(OUT_DIR, "caixin_news_summary.parquet")
    csv_path = os.path.join(OUT_DIR, "caixin_news_summary.csv")
    df.to_parquet(summary_path, index=False)
    df.to_csv(csv_path, index=False, encoding='utf-8-sig')
    print(f"摘要已保存: {summary_path}")
    print(f"CSV已保存: {csv_path}")

    # Step 3: 逐篇抓全文 (后台慢慢跑)
    print(f"\n>>> 第2步：逐篇抓取全文...")
    contents = enrich_with_content(df, sample_only=False)
    df['content'] = contents
    content_hit = sum(1 for c in contents if c is not None)
    print(f"全文获取: {content_hit}/{len(df)} ({content_hit/len(df)*100:.1f}%)")

    # 保存含全文版本
    full_path = os.path.join(OUT_DIR, "caixin_news_full.parquet")
    full_csv = os.path.join(OUT_DIR, "caixin_news_full.csv")
    df.to_parquet(full_path, index=False)
    df.to_csv(full_csv, index=False, encoding='utf-8-sig')

    # Step 4: 分析
    print(f"\n>>> 第3步：数据分析...")
    df_analyzed = analyze(df)

    # 保存分析结果
    df_analyzed.to_parquet(os.path.join(OUT_DIR, "caixin_news_analyzed.parquet"), index=False)

    print(f"\n全部完成。")
    print(f"文件列表:")
    print(f"  摘要: {summary_path}")
    print(f"  全文: {full_path}")
    print(f"  CSV:  {csv_path}")

if __name__ == "__main__":
    main()
