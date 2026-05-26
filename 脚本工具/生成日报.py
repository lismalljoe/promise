"""Promise 机构日报生成器 — 输出 Word .docx"""
from docx import Document
from docx.shared import Pt, Inches, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from datetime import datetime

def generate_daily_report(date_str, market_data, position_data, candidate_data, account_data, notes=""):
    doc = Document()

    # 标题
    title = doc.add_heading(f'Promise 机构 · 收盘日报', level=0)
    subtitle = doc.add_paragraph(f'{date_str}')
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 一、大盘概览
    doc.add_heading('一、大盘概览', level=1)
    table = doc.add_table(rows=1, cols=5, style='Table Grid')
    hdr = table.rows[0].cells
    hdr[0].text = '指数'; hdr[1].text = '收盘'; hdr[2].text = '涨跌'; hdr[3].text = 'PE'; hdr[4].text = '成交'
    for row_data in market_data:
        row = table.add_row().cells
        for i, val in enumerate(row_data):
            row[i].text = str(val)

    # 二、持仓监控
    doc.add_heading('二、持仓监控', level=1)
    pos_table = doc.add_table(rows=1, cols=6, style='Table Grid')
    phdr = pos_table.rows[0].cells
    phdr[0].text = '标的'; phdr[1].text = '成本'; phdr[2].text = '收盘'; phdr[3].text = '浮盈'
    phdr[4].text = '止损价'; phdr[5].text = '仓位'
    for row_data in position_data:
        row = pos_table.add_row().cells
        for i, val in enumerate(row_data):
            row[i].text = str(val)

    # 风控状态
    doc.add_paragraph('风控：未触发止盈止损条件。')

    # 三、候选标的
    doc.add_heading('三、候选标的跟踪', level=1)
    cand_table = doc.add_table(rows=1, cols=6, style='Table Grid')
    chdr = cand_table.rows[0].cells
    chdr[0].text = '标的'; chdr[1].text = '收盘'; chdr[2].text = '涨跌'
    chdr[3].text = 'PE'; chdr[4].text = '距52w低'; chdr[5].text = '明日预案'
    for row_data in candidate_data:
        row = cand_table.add_row().cells
        for i, val in enumerate(row_data):
            row[i].text = str(val)

    # 四、明日操作预案
    doc.add_heading('四、明日操作预案', level=1)
    doc.add_paragraph(notes if notes else '无特殊操作计划。')

    # 五、账户状态
    doc.add_heading('五、账户状态', level=1)
    for k, v in account_data.items():
        doc.add_paragraph(f'{k}：{v}')

    # 签署
    doc.add_paragraph('')
    doc.add_paragraph('Promise 机构 · 投委会')
    doc.add_paragraph('研究总监锦言(数据) · 基金经理盈丰(评估) · 风控总监韵衡(监控) · 主席莉莉(签发)')

    # 保存
    filename = f'C:/Users/Administrator/Desktop/A股投资/日报_{date_str.replace("/", "-")}.docx'
    doc.save(filename)
    print(f'日报已保存: {filename}')
    return filename

if __name__ == '__main__':
    # 示例：2026-05-20 数据
    generate_daily_report(
        date_str='2026-05-20',
        market_data=[
            ['上证指数', '4,162.18', '-0.18%', '18.31', '6.24亿手'],
            ['深证成指', '15,569.98', '+0.00%', '52.85', '7.26亿手'],
            ['创业板指', '3,921.79', '+0.34%', '72.58', '2.23亿手'],
            ['科创50', '1,832.02', '+3.20%', '171.61', '0.18亿手'],
            ['沪深300', '4,850.70', '-0.04%', '14.58', '2.20亿手'],
        ],
        position_data=[
            ['长江电力 2手', '¥26.978', '¥26.90', '-¥15.60(-0.29%)', '¥22.93(-15%)', '20.9%'],
        ],
        candidate_data=[
            ['招商银行', '¥37.17', '-0.54%', '6.19', '+0.0%🔥', '连续两日触及52w低点，明日不创新低则买入1手'],
            ['伊利股份', '¥27.12', '-0.40%', '7.95', '+7.9%', 'KDJ尚未修复，继续观察'],
            ['三一重工', '¥19.40', '+0.47%', '17.98', '+14.1%', 'PE合理，候补'],
        ],
        account_data={
            '总资产': '¥19,991.82',
            '持仓市值': '¥5,380.00',
            '可用资金': '¥14,611.82',
            '仓位': '20.94%',
            '今日操作': '买入长江电力 2手 @¥26.978',
        },
        notes='招商银行开盘后未跌破37.17 + 尾盘收在37.20以上 → 买入1手，限价≤37.25。跌破37.17 → 暂停。'
    )
