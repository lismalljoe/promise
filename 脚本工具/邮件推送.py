"""
Promise 机构 · 邮件推送系统
- 上午 9:00 发送：今日投资建议（盘前）
- 下午 15:30 发送：收盘日报

使用 163 邮箱 SMTP，需提供授权码（非登录密码）
"""
import smtplib
import json
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime
from 自动日报 import fetch_quote, fetch_index, fetch_holdings

# 邮件配置
SMTP_SERVER = "smtp.163.com"
SMTP_PORT = 465
SENDER = "lismalljoe@163.com"
RECEIVER = "lismalljoe@163.com"
# 163邮箱授权码（需在 mail.163.com 设置中开启 SMTP 服务获取）
SMTP_PASSWORD = os.environ.get('MAIL_AUTH_CODE', '')  # 请在环境变量中设置

OUTPUT_DIR = os.path.dirname(__file__)

def send_email(subject, body_html, attachment_path=None):
    """发送邮件"""
    if not SMTP_PASSWORD:
        print("❌ 未设置邮箱授权码！请在环境变量 MAIL_AUTH_CODE 中设置")
        print("   获取方式: mail.163.com → 设置 → POP3/SMTP/IMAP → 开启SMTP → 获取授权码")
        return False

    msg = MIMEMultipart()
    msg['From'] = f'Promise机构 <{SENDER}>'
    msg['To'] = RECEIVER
    msg['Subject'] = subject

    msg.attach(MIMEText(body_html, 'html', 'utf-8'))

    if attachment_path and os.path.exists(attachment_path):
        with open(attachment_path, 'rb') as f:
            part = MIMEBase('application', 'vnd.openxmlformats-officedocument.wordprocessingml.document')
            part.set_payload(f.read())
            encoders.encode_base64(part)
            filename = os.path.basename(attachment_path)
            part.add_header('Content-Disposition', f'attachment; filename="{filename}"')
            msg.attach(part)

    try:
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
            server.login(SENDER, SMTP_PASSWORD)
            server.send_message(msg)
        print(f'✅ 邮件已发送: {subject}')
        return True
    except Exception as e:
        print(f'❌ 发送失败: {e}')
        return False


def morning_report():
    """生成盘前投资建议"""
    today = datetime.now().strftime('%Y-%m-%d')

    # 获取数据
    position = fetch_holdings()
    all_codes = [h['code'] for h in position['holdings']] + [w['code'] for w in position['watchlist']]
    quotes = fetch_quote(all_codes)
    indices = fetch_index()

    # 计算持仓状态
    holdings_html = ""
    total_pnl = 0
    for h in position['holdings']:
        code = h['code']
        if code in quotes:
            q = quotes[code]
            pnl = (q['price'] - h['cost']) * h['shares']
            pnl_pct = (q['price'] / h['cost'] - 1) * 100
            total_pnl += pnl
            stop_dist = (q['price'] / h['stop_loss'] - 1) * 100
            holdings_html += f"""
            <tr>
                <td>{h['name']}</td><td>{h['shares']}股</td>
                <td>¥{h['cost']:.3f}</td><td>¥{q['price']:.2f}</td>
                <td style="color:{'red' if pnl<0 else 'green'}">¥{pnl:.2f} ({pnl_pct:+.2f}%)</td>
                <td>距止损 {stop_dist:.1f}%</td>
            </tr>"""

    # 候选标的
    watch_html = ""
    for w in position['watchlist']:
        code = w['code']
        if code in quotes:
            q = quotes[code]
            watch_html += f"""
            <tr>
                <td>{w['name']}</td><td>¥{q['price']:.2f}</td>
                <td>PE {q['pe']:.2f}</td><td>{w.get('ready_condition', '观察中')}</td>
            </tr>"""

    # 大盘
    idx = indices.get('sh000300', {})
    sh = indices.get('sh000001', {})

    body = f"""
    <html>
    <body style="font-family: 'Microsoft YaHei', sans-serif; max-width: 600px; margin: 0 auto;">
        <h2>💎 Promise 机构 · 今日投资建议</h2>
        <p style="color: #888;">{today} 盘前</p>

        <h3>📊 市场快照</h3>
        <p>沪深300 PE: {idx.get('pe', 'N/A')} | 上证: {sh.get('price', 'N/A')}</p>

        <h3>💰 当前持仓</h3>
        <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;width:100%">
            <tr style="background:#f0f0f0">
                <th>标的</th><th>数量</th><th>成本</th><th>现价</th><th>浮盈</th><th>安全</th>
            </tr>
            {holdings_html}
        </table>
        <p>总浮动盈亏：<b style="color:{'red' if total_pnl<0 else 'green'}">¥{total_pnl:.2f}</b></p>

        <h3>🎯 今日操作建议</h3>
        <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;width:100%">
            <tr style="background:#f0f0f0">
                <th>标的</th><th>现价</th><th>估值</th><th>建议</th>
            </tr>
            {watch_html}
        </table>

        <h3>⚠️ 风控提醒</h3>
        <ul>
            <li>止损纪律：任何持仓跌破-15%立即清仓，不犹豫</li>
            <li>操作纪律：每日最多操作1次，尾盘14:30-15:00执行</li>
            <li>今日操作优先级：{position['watchlist'][0].get('ready_condition', '观察') if position['watchlist'] else '无特殊操作'}</li>
        </ul>

        <hr>
        <p style="color:#999;font-size:12px;">
            Promise 机构 · 投委会 · 自动推送<br>
            数据来源：腾讯行情(gtimg) | 仅供参考，不构成投资建议
        </p>
    </body>
    </html>
    """

    return send_email(f'【Promise】今日投资建议 {today}', body)


def afternoon_report():
    """生成收盘日报并发送"""
    from 自动日报 import generate_report
    report_path = generate_report()
    today = datetime.now().strftime('%Y-%m-%d')

    # 读取持仓数据生成邮件正文
    position = fetch_holdings()
    quotes = fetch_quote([h['code'] for h in position['holdings']])

    holdings_summary = ""
    total_pnl = 0
    for h in position['holdings']:
        code = h['code']
        if code in quotes:
            q = quotes[code]
            pnl = (q['price'] - h['cost']) * h['shares']
            pnl_pct = (q['price'] / h['cost'] - 1) * 100
            total_pnl += pnl
            holdings_summary += f"""
            <tr><td>{h['name']}</td><td>¥{q['price']:.2f}</td>
            <td style="color:{'red' if pnl<0 else 'green'}">¥{pnl:.2f} ({pnl_pct:+.2f}%)</td></tr>"""

    body = f"""
    <html>
    <body style="font-family: 'Microsoft YaHei', sans-serif; max-width: 600px; margin: 0 auto;">
        <h2>📊 Promise 机构 · 收盘日报</h2>
        <p style="color: #888;">{today} 15:30</p>

        <h3>今日持仓表现</h3>
        <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;width:100%">
            <tr style="background:#f0f0f0"><th>标的</th><th>收盘</th><th>浮动</th></tr>
            {holdings_summary}
        </table>
        <p>总浮动：<b style="color:{'red' if total_pnl<0 else 'green'}">¥{total_pnl:.2f}</b></p>

        <h3>📎 完整日报</h3>
        <p>详见附件 Word 文档</p>

        <h3>🔜 明日预案</h3>
        <p>{position['watchlist'][0].get('ready_condition', '继续持有观察') if position['watchlist'] else '无特殊操作'}</p>

        <hr>
        <p style="color:#999;font-size:12px;">Promise 机构 · 自动推送 | 数据来源：腾讯行情</p>
    </body>
    </html>
    """

    return send_email(f'【Promise】收盘日报 {today}', body, report_path)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == 'morning':
        morning_report()
    elif len(sys.argv) > 1 and sys.argv[1] == 'afternoon':
        afternoon_report()
    else:
        print("用法: python 邮件推送.py morning   # 盘前建议")
        print("      python 邮件推送.py afternoon # 收盘日报")
        print("")
        print("⚠️ 请先设置环境变量 MAIL_AUTH_CODE 为163邮箱授权码")
        print("   获取: mail.163.com → 设置 → POP3/SMTP/IMAP → 开启SMTP")
