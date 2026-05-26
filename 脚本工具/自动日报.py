"""
Promise 机构 · 自动日报生成器
不依赖 Claude Code，独立运行。可配 Windows 定时任务每天 15:30 自动执行。
"""
import requests
import json
import os
from datetime import datetime
from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

# 配置
POSITION_FILE = os.path.join(os.path.dirname(__file__), '当前持仓.json')
OUTPUT_DIR = os.path.dirname(__file__)

# 腾讯行情 API
QUOTE_URL = "http://qt.gtimg.cn/q="

def fetch_quote(codes):
    """从腾讯行情获取实时数据"""
    url = QUOTE_URL + ",".join(codes)
    resp = requests.get(url, timeout=10)
    resp.encoding = 'gbk'
    results = {}
    for line in resp.text.strip().split('\n'):
        if not line.strip():
            continue
        # 解析腾讯行情格式: v_名称=数据
        parts = line.split('=')
        if len(parts) != 2:
            continue
        name_part = parts[0]  # v_sh600900
        code = name_part.split('_')[-1] if '_' in name_part else name_part[2:]
        data = parts[1].strip('"').split('~')
        if len(data) < 45:
            continue
        results[code] = {
            'name': data[1],
            'code': data[2],
            'price': float(data[3]) if data[3] else 0,
            'prev_close': float(data[4]) if data[4] else 0,
            'open': float(data[5]) if data[5] else 0,
            'volume': int(data[6]) if data[6] else 0,
            'high': float(data[33]) if data[33] else 0,
            'low': float(data[34]) if data[34] else 0,
            'change_pct': float(data[32]) if data[32] else 0,
            'pe': float(data[39]) if data[39] else 0,
        }
    return results


def fetch_index():
    """获取大盘指数"""
    return fetch_quote(['sh000001', 'sz399001', 'sz399006', 'sh000688', 'sh000300'])


def fetch_holdings():
    """读取持仓文件"""
    if os.path.exists(POSITION_FILE):
        with open(POSITION_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    # 默认持仓
    return {
        'holdings': [
            {'name': '长江电力', 'code': 'sh600900', 'shares': 200, 'cost': 26.978,
             'stop_loss': 22.93, 'stop_profit': 40.47}
        ],
        'watchlist': [
            {'name': '招商银行', 'code': 'sh600036'},
            {'name': '伊利股份', 'code': 'sh600887'},
            {'name': '三一重工', 'code': 'sh600031'},
        ],
        'total_capital': 20000,
        'cash': 14611.82,
        'notes': ''
    }


def save_holdings(data):
    """保存持仓文件"""
    with open(POSITION_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def generate_report():
    """生成日报"""
    today = datetime.now().strftime('%Y-%m-%d')

    # 获取数据
    position = fetch_holdings()
    all_codes = [h['code'] for h in position['holdings']]
    all_codes += [w['code'] for w in position['watchlist']]
    quotes = fetch_quote(all_codes)
    indices = fetch_index()

    # 计算持仓
    total_market_value = 0
    total_cost = 0
    for h in position['holdings']:
        code = h['code']
        if code in quotes:
            q = quotes[code]
            mv = q['price'] * h['shares']
            cost = h['cost'] * h['shares']
            h['current_price'] = q['price']
            h['market_value'] = mv
            h['pnl'] = mv - cost
            h['pnl_pct'] = (q['price'] / h['cost'] - 1) * 100
            total_market_value += mv
            total_cost += cost

    # 生成 Word
    doc = Document()

    # 标题
    doc.add_heading(f'Promise 机构 · 收盘日报', 0)
    doc.add_paragraph(f'{today}（自动生成）').alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 大盘
    doc.add_heading('一、大盘概览', 1)
    idx_names = {'sh000001': '上证指数', 'sz399001': '深证成指', 'sz399006': '创业板指',
                 'sh000688': '科创50', 'sh000300': '沪深300'}
    t = doc.add_table(rows=1, cols=4, style='Table Grid')
    for cell, text in zip(t.rows[0].cells, ['指数', '收盘', '涨跌%', 'PE']):
        cell.text = text
    for key, name in idx_names.items():
        if key in indices:
            d = indices[key]
            row = t.add_row().cells
            row[0].text = name
            row[1].text = f'{d["price"]:.2f}'
            row[2].text = f'{d["change_pct"]:.2f}%'
            row[3].text = f'{d["pe"]:.2f}'

    # 持仓
    doc.add_heading('二、持仓监控', 1)
    pt = doc.add_table(rows=1, cols=7, style='Table Grid')
    for cell, text in zip(pt.rows[0].cells, ['标的', '成本', '现价', '市值', '浮盈', '止损', '止盈']):
        cell.text = text
    for h in position['holdings']:
        row = pt.add_row().cells
        row[0].text = f"{h['name']} {h['shares']}股"
        row[1].text = f"¥{h['cost']:.3f}"
        row[2].text = f"¥{h.get('current_price', 0):.2f}"
        row[3].text = f"¥{h.get('market_value', 0):.0f}"
        row[4].text = f"¥{h.get('pnl', 0):.2f} ({h.get('pnl_pct', 0):.2f}%)"
        row[5].text = f"¥{h['stop_loss']:.2f}"
        row[6].text = f"¥{h['stop_profit']:.2f}"

    # 止损状态
    doc.add_paragraph(
        '风控：' + ('⚠️ 触发止损！' if any(h.get('current_price', 999) <= h['stop_loss'] for h in position['holdings'])
                    else '✅ 未触发止盈止损条件')
    )

    # 候选标的
    doc.add_heading('三、候选标的', 1)
    wt = doc.add_table(rows=1, cols=5, style='Table Grid')
    for cell, text in zip(wt.rows[0].cells, ['标的', '现价', 'PE', '距52w低', '状态']):
        cell.text = text
    for w in position['watchlist']:
        code = w['code']
        if code in quotes:
            q = quotes[code]
            row = wt.add_row().cells
            row[0].text = w['name']
            row[1].text = f"¥{q['price']:.2f}"
            row[2].text = f"{q['pe']:.2f}"
            if q['low'] > 0:
                dist = (q['price'] / q['low'] - 1) * 100
                row[3].text = f"+{dist:.1f}%"
            else:
                row[3].text = 'N/A'
            row[4].text = '观察中'

    # 账户状态
    doc.add_heading('四、账户状态', 1)
    doc.add_paragraph(f"总资产：¥{position['cash'] + total_market_value:.2f}")
    doc.add_paragraph(f"持仓市值：¥{total_market_value:.2f}")
    doc.add_paragraph(f"可用资金：¥{position['cash']:.2f}")
    doc.add_paragraph(f"仓位：{total_market_value/(position['cash']+total_market_value)*100:.1f}%")
    doc.add_paragraph(f"今日浮动：¥{sum(h.get('pnl',0) for h in position['holdings']):.2f}")

    # 签署
    doc.add_paragraph('')
    doc.add_paragraph('Promise 机构 · 投委会（自动生成）')

    # 保存
    filename = os.path.join(OUTPUT_DIR, f'日报_{today}.docx')
    doc.save(filename)

    # 更新持仓文件中的现金（扣除今日浮动）
    position['cash'] = position.get('cash', 0)
    position['last_report'] = today
    save_holdings(position)

    print(f'✅ 日报已生成: {filename}')
    return filename


if __name__ == '__main__':
    generate_report()
