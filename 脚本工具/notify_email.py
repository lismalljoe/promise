#!/usr/bin/env python3
"""
Promise 邮件通知 — QQ邮箱 → 微信提醒
用法: python3 notify_email.py "标题" "内容"
"""
import smtplib, os, sys
from email.mime.text import MIMEText

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")

def load_config():
    cfg = {}
    if os.path.exists(CONFIG_FILE):
        for line in open(CONFIG_FILE, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg

def notify(title, content, retries=3):
    cfg = load_config()
    user = cfg.get("QQ_EMAIL", "")
    pwd = cfg.get("QQ_SMTP_CODE", "")

    msg = MIMEText(content, "plain", "utf-8")
    msg["Subject"] = title
    msg["From"] = user
    msg["To"] = user

    for attempt in range(retries):
        try:
            with smtplib.SMTP_SSL("smtp.qq.com", 465) as s:
                s.login(user, pwd)
                s.sendmail(user, [user], msg.as_string())
            return "sent"
        except Exception as e:
            if attempt < retries - 1:
                import time
                time.sleep(5 * (attempt + 1))
            else:
                return f"failed after {retries} attempts: {e}"

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        print(notify(sys.argv[1], sys.argv[2]))
    else:
        cfg = load_config()
        print("用法: python3 notify_email.py '标题' '内容'")
        print(f"QQ邮箱: {'已配置' if cfg.get('QQ_EMAIL') else '未配置 — 在.env设置QQ_EMAIL和QQ_SMTP_CODE'}")
