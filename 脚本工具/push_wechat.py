#!/usr/bin/env python3
"""
Promise 微信推送 — PushPlus
注册: https://pushplus.plus → 登录 → 个人信息 → 复制Token
用法: python3 push_wechat.py "标题" "内容"
"""
import requests, sys, os

# Token从环境变量或文件读取
TOKEN = os.getenv("PUSHPLUS_TOKEN", "")
if not TOKEN:
    cfg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
    if os.path.exists(cfg):
        for line in open(cfg):
            if line.startswith("PUSHPLUS_TOKEN="):
                TOKEN = line.split("=")[1].strip()

def push(title, content):
    r = requests.post("http://www.pushplus.plus/send", json={
        "token": TOKEN,
        "title": title,
        "content": content,
        "template": "markdown"
    })
    return r.json()

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        print(push(sys.argv[1], sys.argv[2]))
    else:
        print("用法: python3 push_wechat.py '标题' '内容'")
        print(f"Token状态: {'已配置' if TOKEN else '未配置 — 请在.env设置PUSHPLUS_TOKEN'}")
