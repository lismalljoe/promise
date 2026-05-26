#!/usr/bin/env python3
"""
Promise 实时监盘程序
====================
每5分钟拉全市场行情 → 检测异动 → 邮件通知
用法: python3 -u monitor_live.py
"""
import time, os, sys
import smtplib
from email.mime.text import MIMEText
from datetime import datetime

# 配置
CHECK_INTERVAL = 300  # 5分钟
ALERT_PCT = 3.0       # 涨跌幅超过3%触发
WATCH_CODES = ["600900.SH"]  # 持仓监控

def load_env():
    cfg = {}
    env = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
    if os.path.exists(env):
        for line in open(env, encoding="utf-8"):
            line = line.strip()
            if line and "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg

def send_alert(title, body):
    cfg = load_env()
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = f"[Promise] {title}"
    msg["From"] = cfg.get("QQ_EMAIL", "")
    msg["To"] = cfg.get("QQ_EMAIL", "")
    try:
        with smtplib.SMTP_SSL("smtp.qq.com", 465) as s:
            s.login(cfg.get("QQ_EMAIL", ""), cfg.get("QQ_SMTP_CODE", ""))
            s.sendmail(cfg.get("QQ_EMAIL", ""), [cfg.get("QQ_EMAIL", "")], msg.as_string())
    except Exception as e:
        print(f"邮件发送失败: {e}")

def check_market():
    """拉全市场快照，检测异动"""
    try:
        import tushare as ts
        pro = ts.pro_api("6a42ad8d7302746250b16248747ca55fe96b331e261f67f8afaf257b")
        # 当日行情
        today = datetime.now().strftime("%Y%m%d")
        df = pro.daily(trade_date=today)
        if df is None or len(df) == 0:
            # 盘中用stock_basic+实时行情
            return None, "盘中数据未更新"

        alerts = []
        # 大幅涨跌
        big = df[df["pct_chg"].abs() >= ALERT_PCT]
        if len(big):
            top_up = big.nlargest(5, "pct_chg")
            top_dn = big.nsmallest(5, "pct_chg")
            alerts.append(f"异动({len(big)}只涨跌幅>{ALERT_PCT}%):")
            for _, r in top_up.iterrows():
                alerts.append(f"  {r['ts_code']} +{r['pct_chg']:.1f}%")
            for _, r in top_dn.iterrows():
                alerts.append(f"  {r['ts_code']} {r['pct_chg']:.1f}%")

        # 持仓检查
        for code in WATCH_CODES:
            d = df[df["ts_code"] == code]
            if len(d):
                pct = d.iloc[0]["pct_chg"]
                if abs(pct) >= 2:
                    alerts.append(f"持仓{code}: {pct:+.1f}%")

        return df, "\n".join(alerts) if alerts else None
    except Exception as e:
        return None, f"行情拉取失败: {e}"

def main():
    print(f"Promise监盘启动 {datetime.now().strftime('%H:%M:%S')}")
    print(f"检查间隔: {CHECK_INTERVAL}s | 异动阈值: ±{ALERT_PCT}%")
    print(f"监控标的: {WATCH_CODES}")

    last_alert = ""
    while True:
        try:
            df, msg = check_market()
            now = datetime.now().strftime("%H:%M:%S")
            status = f"{now} | 股票:{len(df)}只" if df is not None else f"{now} | {msg}"
            print(status)

            if msg and msg != last_alert and "异动" in msg:
                print(f"触发通知:\n{msg}")
                send_alert("盘中异动", msg)
                last_alert = msg

            # 交易时段检查
            h = datetime.now().hour
            if h < 9 or (h == 9 and datetime.now().minute < 30):
                pass  # 还没开盘
            elif h >= 15:
                print("已收盘")
                break

            time.sleep(CHECK_INTERVAL)
        except KeyboardInterrupt:
            print("监盘停止")
            break

if __name__ == "__main__":
    main()
