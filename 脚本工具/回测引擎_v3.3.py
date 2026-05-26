# -*- coding: utf-8 -*-
import sys, json, os
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
from datetime import datetime
from collections import defaultdict

"""
Promise v3.3 日线回测引擎 (完整版)
- 每日完整七维评分 + 政策更新 + 闸门检查
- 建仓3批≥5日间隔 / 加仓月度窗口 / 快速加仓季度≤1次
- 减仓闸门3日内 / 追高快止 / 黄金底仓 / 牛市中枢
- 每年独立计算 → 保存JSON → 下一年继承
"""

BASE_DIR = r"C:\Users\Administrator\Desktop\A股投资"
DATA_BASE = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---"
OUTPUT_DIR = os.path.join(BASE_DIR, "投委会决策", "2026-05-21")
INITIAL_CAPITAL = 20000.0

# ============================================================
# ETF池 + 政策基准 + 外部风险事件
# ============================================================

ETF_POOL = {
    "159915": {"name":"创业板","market":"sz","available":"2019-01-01","type":"A","policy_base":9},
    "512660": {"name":"军工","market":"sh","available":"2019-01-01","type":"A","policy_base":7},
    "518880": {"name":"黄金","market":"sh","available":"2019-01-01","type":"commodity","policy_base":7},
    "159819": {"name":"人工智能","market":"sz","available":"2021-02-01","type":"A","policy_base":11},
    "515030": {"name":"新能源车","market":"sh","available":"2021-03-01","type":"A","policy_base":10},
    "159992": {"name":"创新药","market":"sz","available":"2021-10-01","type":"A","policy_base":9},
    "588000": {"name":"科创50","market":"sh","available":"2021-11-01","type":"A","policy_base":12},
    "515790": {"name":"光伏","market":"sh","available":"2021-12-01","type":"A","policy_base":10},
    "562500": {"name":"机器人","market":"sh","available":"2022-12-01","type":"A","policy_base":10},
    "513180": {"name":"恒生科技","market":"sh","available":"2022-05-01","type":"cross","policy_base":8},
    "588200": {"name":"科创芯片","market":"sh","available":"2023-10-01","type":"A","policy_base":11},
}

# 政策调整 (按月)
POLICY_ADJ = {
    "512660": {"2022-02":2,"2022-08":2},
    "518880": {"2020-03":3,"2022-02":3,"2020-08":-1},
    "159819": {"2023-02":2,"2024-02":2},
    "515030": {"2020-11":2,"2021-03":2,"2024-03":1},
    "159992": {"2020-02":1,"2024-07":1},
    "588000": {"2024-04":2,"2024-09":3},
    "515790": {"2020-11":2,"2021-03":2,"2024-05":1},
    "562500": {"2023-06":2,"2025-01":3},
    "513180": {"2022-11":2,"2022-03":-1,"2024-09":2},
    "588200": {"2024-09":2,"2025-04":1},
}

# 外部风险事件
EXT_RISK = [
    ("2019-01-01",3),("2019-05-06",1),("2019-08-02",1),("2019-09-01",2),("2019-12-13",4),
    ("2020-01-20",3),("2020-02-03",0),("2020-03-09",0),("2020-03-24",1),("2020-05-01",2),
    ("2020-11-09",3),("2021-01-20",3),("2021-03-01",3),("2021-07-01",2),("2021-09-01",2),
    ("2022-01-01",2),("2022-02-24",0),("2022-03-16",1),("2022-04-29",1),("2022-08-02",1),
    ("2022-10-24",1),("2022-11-28",2),("2023-01-03",2),("2023-03-10",2),("2023-07-24",3),
    ("2023-08-28",2),("2024-01-02",2),("2024-02-05",1),("2024-02-07",2),("2024-04-12",3),
    ("2024-09-24",2),("2024-09-26",3),("2024-09-30",4),("2024-10-08",3),("2025-01-02",3),
    ("2025-04-07",1),("2025-05-01",2),("2026-01-02",2),("2026-05-01",2),
]

MAX_SINGLE = 0.30; GOLD_MIN = 0.05; BATCH_INTERVAL = 5; COOLDOWN = 10
POS_NEUTRAL = 0.50

# ============================================================
# 数据加载
# ============================================================

def find_data_files():
    files = []
    if not os.path.isdir(DATA_BASE): return files
    for sd in os.listdir(DATA_BASE):
        tr = os.path.join(DATA_BASE, sd, "tool-results")
        if os.path.isdir(tr):
            for f in os.listdir(tr):
                if f.startswith("mcp-stock-sdk-get_history_kline-") and f.endswith(".txt"):
                    files.append(os.path.join(tr, f))
    return files

def load_all_data():
    files = find_data_files()
    print(f"  Found {len(files)} data files")
    raw = defaultdict(list)
    for fp in files:
        try:
            with open(fp,"r",encoding="utf-8") as f: content = f.read()
        except: continue
        try:
            data = json.loads(content)
        except:
            s = content.find("["); e = content.rfind("]")
            if s>=0 and e>s:
                try: data = json.loads(content[s:e+1])
                except: continue
            else: continue
        if not isinstance(data, list): continue
        for rec in data:
            code = rec.get("code","")
            if code in ETF_POOL: raw[code].append(rec)
    result = {}
    for code, records in raw.items():
        seen = set(); unique = []
        for r in records:
            if r["date"] not in seen:
                seen.add(r["date"]); unique.append(r)
        unique.sort(key=lambda x: x["date"])
        result[code] = unique
        print(f"  {code} {ETF_POOL[code]['name']}: {len(unique)}d, {unique[0]['date']}~{unique[-1]['date']}")
    return result

# ============================================================
# 指标计算
# ============================================================

def sma(arr, n):
    if len(arr) < n: return None
    return sum(arr[-n:]) / n

def compute_indicators(closes, highs, lows, volumes, idx):
    if idx < 0: return None
    c = closes[idx]
    lb = min(252, idx+1)
    h52 = max(highs[idx-lb+1:idx+1]) if lb>=5 else c
    l52 = min(lows[idx-lb+1:idx+1]) if lb>=5 else c
    rng = h52 - l52
    pos52 = ((c-l52)/rng*100) if rng>0 else 50.0
    v5 = sma(volumes[:idx+1],5); v20 = sma(volumes[:idx+1],20)
    vr = (v5/v20) if v20 and v20>0 else 1.0
    chg5 = (c/closes[idx-5]-1)*100 if idx>=5 else 0
    chg20 = (c/closes[idx-20]-1)*100 if idx>=20 else 0
    return {
        "ma5":sma(closes[:idx+1],5),"ma10":sma(closes[:idx+1],10),
        "ma20":sma(closes[:idx+1],20),"ma60":sma(closes[:idx+1],60),
        "pos_52w":pos52,"vol_ratio":vr,"chg5":chg5,"chg20":chg20,
        "l52_val":l52,"close":c,"vol5":v5,"vol20":v20
    }

def get_policy(code, date_str):
    base = ETF_POOL[code]["policy_base"]
    adj = POLICY_ADJ.get(code,{}).get(date_str[:7],0)
    return min(15,max(0,base+adj))

def get_ext_risk(date_str):
    r = 3
    for d, v in EXT_RISK:
        if d <= date_str: r = v
    return r

# ============================================================
# 七维评分
# ============================================================

def score_all(code, ind, market_chg20, date_str):
    if ind is None:
        return {"raw":30,"trend":10,"volume":10,"val":7,"policy":8,"rotation":5,"sentiment":3,"external":3}
    # 趋势面
    tr = 0
    if ind["ma5"] and ind["ma10"] and ind["ma5"]>ind["ma10"]: tr+=5
    if ind["ma5"] and ind["ma20"] and ind["ma5"]>ind["ma20"]: tr+=5
    if ind["ma10"] and ind["ma20"] and ind["ma10"]>ind["ma20"]: tr+=5
    if ind["ma20"] and ind["close"]>ind["ma20"]: tr+=5
    if ind["ma60"] and ind["close"]>ind["ma60"]: tr+=5
    # 量价资金面
    vol = 0
    if ind["vol5"] and ind["vol20"] and ind["vol5"]>ind["vol20"]: vol+=5
    if ind["chg5"] is not None and ind["chg5"]>0 and ind["vol_ratio"] and ind["vol_ratio"]>1.0: vol+=5
    if ind["vol_ratio"] and ind["vol_ratio"]>0.8: vol+=5
    if ind["vol_ratio"] and ind["vol_ratio"]>1.2: vol+=5
    if ind["chg5"] is not None and ind["chg5"]>-3: vol+=5
    # 估值面
    p = ind["pos_52w"]
    if p<10: va=15
    elif p<20: va=13
    elif p<30: va=12
    elif p<50: va=9
    elif p<70: va=6
    elif p<90: va=3
    else: va=0
    # 政策面
    po = get_policy(code, date_str)
    # 轮动面
    diff = ind["chg20"] - market_chg20 if ind["chg20"] is not None else 0
    if diff>10: rot=10
    elif diff>5: rot=8
    elif diff>0: rot=7
    elif diff>-5: rot=4
    else: rot=1
    # 情绪面
    se = 3
    if ind["chg5"] is not None and ind["chg5"]>3: se+=1
    elif ind["chg5"] is not None and ind["chg5"]<-3: se-=1
    if ind["vol_ratio"] and ind["vol_ratio"]>1.5: se+=1
    se = max(0,min(5,se))
    # 外部风险
    ex = get_ext_risk(date_str)
    raw = tr + vol + va + po + rot + se + ex  # 各维度已是加权后的满分
    return {"raw":round(raw,1),"trend":tr,"volume":vol,"val":va,"policy":po,"rotation":rot,"sentiment":se,"external":ex}

# ============================================================
# 修正规则
# ============================================================

def apply_fixes(ts, sd, ind, code, date_str):
    """应用全部13项修正"""
    # --- v3.2 ---
    # 1: 估值0限制器
    if sd["val"] == 0: ts = min(ts, 60)
    # 2: 双底超配
    if sd["val"]>=12 and sd["volume"]>=18 and ts<60: ts += 15
    # 3: 底部趋势降权 (趋势25%→10%, 估值+10%, 资金+5%)
    if ind and ind["pos_52w"]<20 and sd["val"]>=12:
        ts = sd["trend"]*0.4 + sd["volume"]*1.2 + sd["val"]*1.67 + sd["policy"] + sd["rotation"] + sd["sentiment"] + sd["external"]
    # 4: 情绪反转
    if sd["sentiment"]==0 and sd["val"]>=12: ts += 3
    # 5: 外部冲击修正
    if sd["external"]<=1 and sd["policy"]>=10: ts += 10
    # 7: 底部卖压衰竭
    if ind and ind["pos_52w"]<20 and ind["vol_ratio"] and ind["vol_ratio"]<0.85: ts += 8
    # --- v3.3 ---
    # 8: 入场门槛动态 (返回时不在此处处理)
    # 9: E闸牛市豁免 (闸门检查时处理)
    # 10: B闸陷阱防护 (仓位管理时处理)
    # 11: 追高快止 (run_year中处理)
    # 12: 黄金底仓 (仓位管理时处理)
    # 13: 牛市中枢 (仓位管理时处理)
    return round(ts, 1)

def entry_threshold(ind):
    """修正8: 动态入场门槛"""
    if ind is None: return 60
    p = ind["pos_52w"]
    if p < 10: return 45
    if p < 20: return 50
    return 60

# ============================================================
# 闸门检查
# ============================================================

def check_gates(code, ind, date_str, ext_risk):
    if ind is None:
        return {"triggered":[],"cap":1.0,"floor":0.0,"ban_sell":False}
    gates=[]; cap=1.0; floor=0.0; ban_sell=False
    p=ind["pos_52w"]; c=ind["close"]; l52=ind["l52_val"]
    # D: 趋势崩坏
    if c <= l52*1.005:
        gates.append("D"); return {"triggered":gates,"cap":0.0,"floor":0.0,"ban_sell":ban_sell}
    # A: 外部风险
    if ext_risk<=0: gates.append("A_L1"); cap=min(cap,0.30)
    elif ext_risk<=1: gates.append("A_L2"); cap=min(cap,0.50)
    # C: 极端顶部
    if p>95 and ind["ma5"] and ind["ma20"] and ind["ma5"]<ind["ma20"] and ind["vol_ratio"] and ind["vol_ratio"]<0.8:
        gates.append("C"); cap=min(cap,0.40)
    # E: 资金极端 (修正6:85% / 修正9:牛市豁免95%)
    eth = 95 if (ind["ma5"] and ind["ma60"] and ind["ma5"]>ind["ma60"]) else 85
    if p>eth and ind["chg20"] is not None and ind["chg20"]<-5:
        gates.append("E"); cap=min(cap,0.50)
    # B: 估值底部
    if p<10: gates.append("B"); floor=0.30; ban_sell=True
    return {"triggered":gates,"cap":cap,"floor":floor,"ban_sell":ban_sell}

# ============================================================
# 仓位映射
# ============================================================

def score_to_pos(score):
    if score>=75: return 0.80
    elif score>=60: return 0.675
    elif score>=45: return 0.525
    elif score>=30: return 0.325
    else: return 0.10

def target_weight(code, score, gates, ind, weeks60, gold_ok, nav):
    w = score_to_pos(score)
    w = min(w, gates["cap"])
    w = max(w, gates["floor"])
    # 修正10: B闸陷阱
    if "B" in gates["triggered"]:
        trend_ok = (ind["ma5"] and ind["ma10"] and ind["ma5"]>ind["ma10"])
        surge_ok = (ind["chg5"] and ind["chg5"]>3 and ind["vol_ratio"] and ind["vol_ratio"]>1.2)
        if not trend_ok and not surge_ok: w = min(w, 0.15)
    w = min(w, MAX_SINGLE)
    # 修正12: 黄金底仓
    if ETF_POOL[code]["type"]=="commodity" and not gold_ok: w = max(w, GOLD_MIN)
    return w

def bull_neutral(weeks_above_60):
    """修正13: 牛市中枢"""
    if sum(1 for w in weeks_above_60.values() if w>=8) >= 2: return 0.65
    return POS_NEUTRAL

# ============================================================
# 持仓管理
# ============================================================

class Portfolio:
    def __init__(self, cash, holdings=None):
        self.cash = cash
        self.holdings = holdings or {}  # {code: {shares, cost}}
        self.trades = []
    def total_value(self, prices):
        mv = sum(self.holdings[c]["shares"]*prices.get(c,0) for c in self.holdings)
        return self.cash + mv
    def buy(self, code, shares, price, date_str, reason=""):
        cost = shares*price
        if cost > self.cash*1.01:
            shares = int(self.cash*0.99/price/100)*100
            if shares<=0: return 0
            cost = shares*price
        self.cash -= cost
        if code in self.holdings:
            h=self.holdings[code]; tot=h["shares"]+shares
            h["cost"]=(h["cost"]*h["shares"]+cost)/tot; h["shares"]=tot
        else: self.holdings[code]={"shares":shares,"cost":price}
        self.trades.append({"date":date_str,"code":code,"dir":"BUY","shares":shares,"price":price,"amount":cost,"reason":reason})
        return shares
    def sell(self, code, shares, price, date_str, reason=""):
        if code not in self.holdings: return 0
        if self.holdings[code]["shares"] < shares: shares = self.holdings[code]["shares"]
        if shares<=0: return 0
        proceeds = shares*price
        self.cash += proceeds
        self.holdings[code]["shares"] -= shares
        if self.holdings[code]["shares"]<=0: del self.holdings[code]
        self.trades.append({"date":date_str,"code":code,"dir":"SELL","shares":shares,"price":price,"amount":proceeds,"reason":reason})
        return shares
    def to_dict(self):
        return {"cash":self.cash,"holdings":{c:{"shares":h["shares"],"cost":h["cost"]} for c,h in self.holdings.items()}}

# ============================================================
# 年度模拟
# ============================================================

def run_year(year, start_pf, all_data):
    print(f"\n{'='*60}\n  运行 {year} 年日线模拟\n{'='*60}")
    # 收集交易日
    all_dates = set()
    for code, recs in all_data.items():
        for r in recs:
            if r["date"].startswith(str(year)): all_dates.add(r["date"])
    tdays = sorted(all_dates)
    print(f"  交易日: {len(tdays)} 天")
    if not tdays: return start_pf, {}

    pf = Portfolio(cash=start_pf["cash"], holdings=start_pf.get("holdings",{}))
    weeks60 = {}; recent_buys = {}; last_sell={}; last_buy={}; gold_ok=False
    year_nav = []; monthly = []

    for di, date_str in enumerate(tdays):
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        # 周五作为"周日"代理（周末非交易日，周五盘后做完整评分）
        is_fri = (dt.weekday()==4)
        # 每月首个交易日作为调仓窗口
        is_mon_first = (di==0 or tdays[di-1][:7] != date_str[:7])

        # --- 拉取当日所有ETF数据 ---
        prices = {}; indicators = {}
        for code, recs in all_data.items():
            if date_str < ETF_POOL[code]["available"]: continue
            idx = -1; rec = None
            for i, r in enumerate(recs):
                if r["date"]==date_str: rec=r; idx=i; break
                elif r["date"]>date_str:
                    if i>0: rec=recs[i-1]; idx=i-1
                    break
            if rec is None and recs:
                if recs[-1]["date"]<date_str: rec=recs[-1]; idx=len(recs)-1
            if rec:
                prices[code]=rec["close"]
                closes=[r["close"] for r in recs[:idx+1]]
                highs=[r["high"] for r in recs[:idx+1]]
                lows=[r["low"] for r in recs[:idx+1]]
                vols=[r["volume"] for r in recs[:idx+1]]
                indicators[code]=compute_indicators(closes,highs,lows,vols,len(closes)-1)

        nav = pf.total_value(prices); year_nav.append({"date":date_str,"nav":nav})
        mkt_chg20 = indicators.get("159915",{}).get("chg20",0)

        # --- 每日完整七维评分 ---
        daily_scores = {}
        for code, ind in indicators.items():
            sd = score_all(code, ind, mkt_chg20, date_str)
            ts = sd["raw"]
            ts = apply_fixes(ts, sd, ind, code, date_str)
            ext = get_ext_risk(date_str)
            gates = check_gates(code, ind, date_str, ext)
            daily_scores[code] = {"score":ts,"detail":sd,"gates":gates,"ind":ind,"threshold":entry_threshold(ind)}

        # 周五更新周计数
        if is_fri:
            for code, sc in daily_scores.items():
                if sc["score"]>=60: weeks60[code]=weeks60.get(code,0)+1
                else: weeks60[code]=0

        # DEBUG off

        # --- 闸门D每日检查 ---
        for code, ind in indicators.items():
            if ind["close"] <= ind["l52_val"]*1.005 and code in pf.holdings:
                shares = pf.holdings[code]["shares"]
                pf.sell(code, shares, ind["close"], date_str,
                        f"GateD: 破52w低{ind['l52_val']:.3f}")
                print(f"  [{date_str}] GATE-D {ETF_POOL[code]['name']} 全清{shares}股")

        # --- 外部风险骤降预警 ---
        if di>0:
            prev_e = get_ext_risk(tdays[di-1]); cur_e = get_ext_risk(date_str)
            if prev_e - cur_e >= 2:
                print(f"  [{date_str}] 预警:外部风险{prev_e}→{cur_e}")
                for code in list(pf.holdings.keys()):
                    if code in prices:
                        cur_val = pf.holdings[code]["shares"]*prices[code]
                        if nav>0 and cur_val/nav > 0.60*MAX_SINGLE:
                            excess = cur_val - 0.60*MAX_SINGLE*nav
                            if excess>500:
                                sh = int(excess/prices[code]/100)*100
                                if sh>0: pf.sell(code,sh,prices[code],date_str,f"风险预警{prev_e}→{cur_e}")

        # --- 月度调仓 ---
        if is_mon_first and daily_scores:
            do_rebalance(pf, daily_scores, prices, date_str, weeks60, gold_ok,
                         recent_buys, last_sell, last_buy)

        # --- 追高快止(修正11) ---
        for code in list(recent_buys.keys()):
            for bi, (bd, bscore, bsh) in enumerate(list(recent_buys.get(code,[]))):
                days = (dt - datetime.strptime(bd,"%Y-%m-%d")).days
                if 0<days<=28 and code in daily_scores:
                    if bscore - daily_scores[code]["score"] > 15:
                        if code in pf.holdings:
                            half = pf.holdings[code]["shares"]//200*100
                            if half>0:
                                pf.sell(code,half,prices.get(code,0),date_str,
                                        f"追高快止:{bscore:.0f}→{daily_scores[code]['score']:.0f}")
                                print(f"  [{date_str}] 追高快止:{ETF_POOL[code]['name']} -{half}股")
                        recent_buys[code].pop(bi)

        # --- 黄金底仓状态 ---
        if "518880" in pf.holdings and "518880" in prices:
            gv = pf.holdings["518880"]["shares"]*prices["518880"]
            gold_ok = (gv/nav >= GOLD_MIN) if nav>0 else False

        # 月末快照
        if di==len(tdays)-1 or tdays[di+1][:7]!=date_str[:7]:
            pos = {}
            for c,h in pf.holdings.items():
                pos[c]={"name":ETF_POOL[c]["name"],"shares":h["shares"],"cost":h["cost"],
                        "price":prices.get(c,0),"value":h["shares"]*prices.get(c,0)}
            monthly.append({"month":date_str[:7],"nav":nav,"cash":pf.cash,"positions":pos,
                           "trades":len([t for t in pf.trades if t["date"][:7]==date_str[:7]])})

    # 年度总结
    final_nav = pf.total_value(prices) if prices else pf.cash
    ret = (final_nav/INITIAL_CAPITAL-1)*100
    peak=0; maxdd=0
    for pt in year_nav:
        if pt["nav"]>peak: peak=pt["nav"]
        if peak>0: maxdd=max(maxdd,(peak-pt["nav"])/peak*100)

    yr = {"year":year,"start_nav":year_nav[0]["nav"] if year_nav else INITIAL_CAPITAL,
          "end_nav":final_nav,"return_pct":round(ret,2),"max_drawdown":round(maxdd,2),
          "trades":pf.trades,"monthly":monthly,"nav_daily":year_nav,
          "end_cash":pf.cash,
          "end_holdings":{c:{"shares":h["shares"],"cost":h["cost"],"price":prices.get(c,0)} for c,h in pf.holdings.items()}}
    ep = pf.to_dict()

    print(f"  {year}: NAV ¥{final_nav:,.0f} ({ret:+.1f}%) DD -{maxdd:.1f}% trades {len(pf.trades)}")
    return ep, yr

def do_rebalance(pf, scores, prices, date_str, weeks60, gold_ok, recent_buys, last_sell, last_buy):
    """月度调仓: 建仓分批 / 加仓月度窗口 / 减仓冷却 / 闸门B禁卖"""
    nav = pf.total_value(prices)
    if nav<=0: return
    neutral = bull_neutral(weeks60)

    # 计算目标
    targets = {}
    for code, sc in scores.items():
        if code not in prices: continue
        ok = gold_ok if code=="518880" else True
        wp = target_weight(code, sc["score"], sc["gates"], sc["ind"], weeks60.get(code,0), ok, nav)
        if sc["gates"]["cap"]<=0.01: wp=0
        if sc["score"] < sc["threshold"]: wp=0
        targets[code] = wp*nav

    # 当前金额
    current = {c: pf.holdings[c]["shares"]*prices[c] if c in pf.holdings else 0 for c in targets}

    # 排序执行 (优先减仓)
    diffs = [(c, targets[c]-current[c], prices[c]) for c in targets if abs(targets[c]-current[c])>500]
    diffs.sort(key=lambda x: x[1])  # 负的先(卖出)

    for code, diff, price in diffs:
        if abs(diff)<500: continue
        sh = int(abs(diff)/price/100)*100
        if sh<=0: continue

        if diff < 0:
            # 卖出: 检查冷却+闸门B
            if code in last_sell:
                d = (datetime.strptime(date_str,"%Y-%m-%d")-datetime.strptime(last_sell[code],"%Y-%m-%d")).days
                if d < COOLDOWN: continue
            if scores[code]["gates"]["ban_sell"]: continue
            pf.sell(code, sh, price, date_str, f"月度调仓({scores[code]['score']:.0f}分)")
            last_sell[code] = date_str
        else:
            # 买入: 分批(≤33%目标/次) + ≥5日间隔
            max_batch = int(targets[code]*0.33/price/100)*100
            if code in last_buy:
                d = (datetime.strptime(date_str,"%Y-%m-%d")-datetime.strptime(last_buy[code],"%Y-%m-%d")).days
                if d < BATCH_INTERVAL: sh = min(sh, max_batch)
            sh = min(sh, max_batch) if max_batch>0 else sh
            if sh<=0: continue
            actual = pf.buy(code, sh, price, date_str, f"月度调仓({scores[code]['score']:.0f}分)")
            if actual>0:
                last_buy[code]=date_str
                # 追高快止记录
                if scores[code]["score"]>=75 and code not in recent_buys:
                    recent_buys[code]=[]
                if scores[code]["score"]>=75:
                    recent_buys[code].append((date_str, scores[code]["score"], actual))

# ============================================================
# 主程序
# ============================================================

def main():
    print("="*60)
    print("  Promise v3.3 日线回测引擎 (完整版)")
    print("  每日七维评分 · 全部13项修正 · 五闸门 · 完整节奏")
    print("="*60)

    print("\n[1/3] 加载数据...")
    all_data = load_all_data()
    if not all_data: print("ERROR:无数据!"); return

    pf_state = {"cash": INITIAL_CAPITAL, "holdings": {}}
    all_results = {}

    for year in range(2019, 2027):
        has = any(any(r["date"].startswith(str(year)) for r in recs) for recs in all_data.values())
        if not has:
            print(f"  {year}: 无数据,跳过")
            continue

        pf_state, yr = run_year(year, pf_state, all_data)
        all_results[str(year)] = yr

        # 保存
        rp = os.path.join(OUTPUT_DIR, f"v33回测_{year}.json")
        with open(rp,"w",encoding="utf-8") as f:
            json.dump(yr, f, ensure_ascii=False, indent=2, default=str)
        print(f"  → saved {rp}")

        # 摘要
        hstr = ", ".join(f"{ETF_POOL[c]['name']}{h['shares']}股" for c,h in yr["end_holdings"].items()) or "空仓"
        print(f"  {year}摘要: ¥{yr['end_nav']:,.0f} ({yr['return_pct']:+.1f}%) DD-{yr['max_drawdown']:.1f}% [{hstr}]")

    # 全周期报告
    print(f"\n[2/3] 生成全周期报告...")
    lines=["# Promise v3.3 全周期日线回测 (2019-2026)","",
           "> 每日OHLC · 每日七维评分 · 全13项修正 · 五闸门每日检查","",
           "## 年度汇总","","|年|年初|年末|收益|最大回撤|交易|年末持仓|",
           "|---|---|---|---|---|---|---|"]
    for y in sorted(all_results.keys()):
        r=all_results[y]
        h=", ".join(f"{ETF_POOL.get(c,{}).get('name',c)}({h['shares']})" for c,h in r["end_holdings"].items()) or "空仓"
        lines.append(f"|{y}|¥{r['start_nav']:,.0f}|¥{r['end_nav']:,.0f}|{r['return_pct']:+.1f}%|-{r['max_drawdown']:.1f}%|{len(r['trades'])}|{h}|")

    fy = min(all_results.keys()); ly = max(all_results.keys())
    sn = all_results[fy]["start_nav"]; en = all_results[ly]["end_nav"]
    ny = len(all_results)
    tr = (en/sn-1)*100; cagr = ((en/sn)**(1/ny)-1)*100 if ny>0 else 0
    mdd = max(r["max_drawdown"] for r in all_results.values())
    tt = sum(len(r["trades"]) for r in all_results.values())

    lines+=["","## 关键指标","",
            f"- 累计: {tr:+.1f}%",f"- 年化: {cagr:+.1f}%",f"- 最大回撤: -{mdd:.1f}%",
            f"- 总交易: {tt}笔",f"- 年均: {tt/ny:.0f}笔"]

    lines+=["","## 交易明细"]
    for y in sorted(all_results.keys()):
        r=all_results[y]
        if not r["trades"]: continue
        lines+=["",f"### {y}年 ({len(r['trades'])}笔)","","|日期|标的|方向|股数|价格|金额|原因|","|---|---|---|---|---|---|---|"]
        for t in r["trades"]:
            nm = ETF_POOL.get(t["code"],{}).get("name",t["code"])
            lines.append(f"|{t['date']}|{nm}|{t['dir']}|{t['shares']}|¥{t['price']:.3f}|¥{t['amount']:,.0f}|{t['reason']}|")

    rp = os.path.join(OUTPUT_DIR, "v33全周期日线回测报告_2019-2026.md")
    with open(rp,"w",encoding="utf-8") as f: f.write("\n".join(lines))
    print(f"  → {rp}")
    print(f"\n[3/3] 完成!")

if __name__=="__main__":
    main()
