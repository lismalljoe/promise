#!/usr/bin/env python3
"""Promise 微信推送 · 通过 PushPlus"""
import os
import json
import urllib.request

TOKEN = os.getenv("PUSHPLUS_TOKEN", "")
if not TOKEN:
    TOKEN = open(os.path.expanduser("~/promise/.env")).readline().split("=")[1].strip()

def push(title: str, content: str, template: str = "markdown"):
    """推送到微信"""
    url = "http://www.pushplus.plus/send"
    data = {
        "token": TOKEN,
        "title": title,
        "content": content,
        "template": template,
    }
    req = urllib.request.Request(
        url, data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"}
    )
    resp = urllib.request.urlopen(req)
    return json.loads(resp.read())

if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3:
        push(sys.argv[1], sys.argv[2])
    else:
        push("Promise 测试", "莉莉云端监盘已就绪 ✅")
