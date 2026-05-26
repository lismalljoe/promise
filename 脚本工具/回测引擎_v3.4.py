"""
Promise v3.4 日线回测引擎 (四层频率版)
- 第1层: 每日监控(闸门扫描+止损检查+回撤监控) — 不评分、不调仓
- 第2层: 周度评分(每周五完整七维评分+13项修正)
- 第3层: 月度决策(每月首交易日调仓: 分批建仓+≤5只上限+冷却期)
- 第4层: 闸门即时触发(GateD双日确认+硬止损+大盘空仓)
"""
import json, os, sys
if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
from datetime import datetime
from collections import defaultdict

BASE_DIR = r"C:\Users\Administrator\Desktop\A股投资"
DATA_BASE = r"C:\Users\Administrator\.claude\projects\C--Users-Administrator-Desktop-A---"
OUTPUT_DIR = os.path.join(BASE_DIR, "投委会决策", "2026-05-21")
INITIAL_CAPITAL = 20000.0

# ============================================================
# 配置
# ============================================================

ETF_POOL = {
    "159915":{"name":"创业板","available":"2019-01-01","type":"A","policy_base":9},
    "512660":{"name":"军工","available":"2019-01-01","type":"A","policy_base":7},
    "518880":{"name":"黄金","available":"2019-01-01","type":"commodity","policy_base":7},
    "159819":{"name":"人工智能","available":"2021-02-01","type":"A","policy_base":11},
    "515030":{"name":"新能源车","available":"2021-03-01","type":"A","policy_base":10},
    "159992":{"name":"创新药","available":"2021-10-01","type":"A","policy_base":9},
    "588000":{"name":"科创50","available":"2021-11-01","type":"A","policy_base":12},
    "515790":{"name":"光伏","available":"2021-12-01","type":"A","policy_base":10},
    "562500":{"name":"机器人","available":"2022-12-01","type":"A","policy_base":10},
    "513180":{"name":"恒生科技","available":"2022-05-01","type":"cross","policy_base":8},
    "588200":{"name":"科创芯片","available":"2023-10-01","type":"A","policy_base":11},
}

POLICY_ADJ = {
    "512660":{"2022-02":2,"2022-08":2},"518880":{"2020-03":3,"2022-02":3,"2020-08":-1},
    "159819":{"2023-02":2,"2024-02":2},"515030":{"2020-11":2,"2021-03":2,"2024-03":1},
    "159992":{"2020-02":1,"2024-07":1},"588000":{"2024-04":2,"2024-09":3},
    "515790":{"2020-11":2,"2021-03":2,"2024-05":1},"562500":{"2023-06":2,"2025-01":3},
    "513180":{"2022-11":2,"2022-03":-1,"2024-09":2},"588200":{"2024-09":2,"2025-04":1},
}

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

MAX_SINGLE = 0.30; GOLD_MIN = 0.05; POS_NEUTRAL = 0.50
BATCH_INTERVAL = 5; COOLDOWN = 10
GATED_COOLDOWN_ETF = 30; GATED_COOLDOWN_ACCT = 10
MAX_HOLDINGS = 5; HARD_STOP_WARN = -0.12; HARD_STOP_CLEAR = -0.15
DD_WARN = 0.15; DD_FORCE = 0.18

# ============================================================
# 数据加载 (同v3.3)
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
    files = find_data_files(); raw = defaultdict(list)
    for fp in files:
        try:
            with open(fp,"r",encoding="utf-8") as f: content = f.read()
        except: continue
        try: data = json.loads(content)
        except:
            s=content.find("["); e=content.rfind("]")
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
        seen=set(); unique=[]
        for r in records:
            if r["date"] not in seen: seen.add(r["date"]); unique.append(r)
        unique.sort(key=lambda x: x["date"])
        result[code] = unique
    return result

# ============================================================
# 指标计算与评分 (同v3.3, 略精简)
# ============================================================

def sma(arr, n):
    if len(arr)<n: return None
    return sum(arr[-n:])/n

def compute_indicators(closes, highs, lows, volumes, idx):
    if idx < 0: return None
    c = closes[idx]; lb = min(252, idx+1)
    h52 = max(highs[idx-lb+1:idx+1]) if lb>=5 else c
    l52 = min(lows[idx-lb+1:idx+1]) if lb>=5 else c
    rng = h52-l52; pos52 = ((c-l52)/rng*100) if rng>0 else 50.0
    v5=sma(volumes[:idx+1],5); v20=sma(volumes[:idx+1],20)
    vr = (v5/v20) if v20 and v20>0 else 1.0
    chg5 = (c/closes[idx-5]-1)*100 if idx>=5 else 0
    chg20 = (c/closes[idx-20]-1)*100 if idx>=20 else 0
    return {"ma5":sma(closes[:idx+1],5),"ma10":sma(closes[:idx+1],10),
            "ma20":sma(closes[:idx+1],20),"ma60":sma(closes[:idx+1],60),
            "pos_52w":pos52,"vol_ratio":vr,"chg5":chg5,"chg20":chg20,
            "l52_val":l52,"close":c,"vol5":v5,"vol20":v20}

def get_policy(code, date_str):
    base = ETF_POOL[code]["policy_base"]
    adj = POLICY_ADJ.get(code,{}).get(date_str[:7],0)
    return min(15,max(0,base+adj))

def get_ext_risk(date_str):
    r=3
    for d,v in EXT_RISK:
        if d<=date_str: r=v
    return r

def score_all(code, ind, market_chg20, date_str):
    if ind is None: return {"raw":30,"trend":10,"volume":10,"val":7,"policy":8,"rotation":5,"sentiment":3,"external":3}
    tr=0
    if ind["ma5"] and ind["ma10"] and ind["ma5"]>ind["ma10"]: tr+=5
    if ind["ma5"] and ind["ma20"] and ind["ma5"]>ind["ma20"]: tr+=5
    if ind["ma10"] and ind["ma20"] and ind["ma10"]>ind["ma20"]: tr+=5
    if ind["ma20"] and ind["close"]>ind["ma20"]: tr+=5
    if ind["ma60"] and ind["close"]>ind["ma60"]: tr+=5
    vol=0
    if ind["vol5"] and ind["vol20"] and ind["vol5"]>ind["vol20"]: vol+=5
    if ind["chg5"] is not None and ind["chg5"]>0 and ind["vol_ratio"] and ind["vol_ratio"]>1.0: vol+=5
    if ind["vol_ratio"] and ind["vol_ratio"]>0.8: vol+=5
    if ind["vol_ratio"] and ind["vol_ratio"]>1.2: vol+=5
    if ind["chg5"] is not None and ind["chg5"]>-3: vol+=5
    p=ind["pos_52w"]
    if p<10: va=15
    elif p<20: va=13
    elif p<30: va=12
    elif p<50: va=9
    elif p<70: va=6
    elif p<90: va=3
    else: va=0
    po=get_policy(code, date_str)
    diff = ind["chg20"]-market_chg20 if ind["chg20"] is not None else 0
    if diff>10: rot=10
    elif diff>5: rot=8
    elif diff>0: rot=7
    elif diff>-5: rot=4
    else: rot=1
    se=3
    if ind["chg5"] is not None and ind["chg5"]>3: se+=1
    elif ind["chg5"] is not None and ind["chg5"]<-3: se-=1
    if ind["vol_ratio"] and ind["vol_ratio"]>1.5: se+=1
    se=max(0,min(5,se))
    ex=get_ext_risk(date_str)
    raw = tr + vol + va + po + rot + se + ex
    return {"raw":round(raw,1),"trend":tr,"volume":vol,"val":va,"policy":po,"rotation":rot,"sentiment":se,"external":ex}

def apply_fixes(ts, sd, ind, code, date_str):
    if sd["val"]==0: ts=min(ts,60)
    if sd["val"]>=12 and sd["volume"]>=18 and ts<60: ts+=15
    if ind and ind["pos_52w"]<20 and sd["val"]>=12:
        ts = sd["trend"]*0.4 + sd["volume"]*1.2 + sd["val"]*1.67 + sd["policy"] + sd["rotation"] + sd["sentiment"] + sd["external"]
    if sd["sentiment"]==0 and sd["val"]>=12: ts+=3
    if sd["external"]<=1 and sd["policy"]>=10: ts+=10
    if ind and ind["pos_52w"]<20 and ind["vol_ratio"] and ind["vol_ratio"]<0.85: ts+=8
    return round(ts,1)

def entry_threshold(ind):
    if ind is None: return 60
    p=ind["pos_52w"]
    if p<10: return 45
    if p<20: return 50
    return 60

# ============================================================
# 闸门检查 (v3.4: GateD增加双日确认机制)
# ============================================================

class GateTracker:
    """追踪GateD待确认状态"""
    def __init__(self):
        self.pending_d = {}  # {code: (date, low_val)} GateD待确认
        self.triggered_d = set()  # 本日确认触发的code
        self.d_history = []  # [(date, code)] GateD触发历史

    def check_d(self, code, ind, date_str):
        """GateD检查: 日线检测 → 待确认 → 次日收盘确认"""
        if code in self.pending_d:
            pend_date, pend_low = self.pending_d[code]
            # 检查确认: 次日收盘是否仍在52w低点以下
            if ind["close"] <= pend_low:
                # 确认! GateD触发
                self.triggered_d.add(code)
                self.d_history.append((date_str, code))
                del self.pending_d[code]
                return True
            else:
                # 假突破, 取消待确认
                del self.pending_d[code]

        # 新检测: 收盘价跌破52周低点
        if ind["close"] <= ind["l52_val"]:
            # 幅度过滤: 跌破幅度≥1% → 待确认; <1% → 忽略(噪音)
            pct_below = (ind["l52_val"] - ind["close"]) / ind["l52_val"] * 100
            if pct_below >= 1.0:
                self.pending_d[code] = (date_str, ind["l52_val"])
        return False

gate_tracker = GateTracker()

def check_gates(code, ind, date_str, ext_risk):
    if ind is None: return {"triggered":[],"cap":1.0,"floor":0.0,"ban_sell":False}
    gates=[]; cap=1.0; floor=0.0; ban_sell=False
    p=ind["pos_52w"]; c=ind["close"]

    # D: 趋势崩坏 (双日确认版)
    if code in gate_tracker.triggered_d:
        gates.append("D_CONFIRMED"); gate_tracker.triggered_d.discard(code)
        return {"triggered":gates,"cap":0.0,"floor":0.0,"ban_sell":ban_sell}

    # A: 外部风险
    if ext_risk<=0: gates.append("A_L1"); cap=min(cap,0.30)
    elif ext_risk<=1: gates.append("A_L2"); cap=min(cap,0.50)

    # C: 极端顶部
    if p>95 and ind["ma5"] and ind["ma20"] and ind["ma5"]<ind["ma20"] and ind["vol_ratio"] and ind["vol_ratio"]<0.8:
        gates.append("C"); cap=min(cap,0.40)

    # E: 资金极端 (修正9:牛市豁免95%)
    eth = 95 if (ind["ma5"] and ind["ma60"] and ind["ma5"]>ind["ma60"]) else 85
    if p>eth and ind["chg20"] is not None and ind["chg20"]<-5:
        gates.append("E"); cap=min(cap,0.50)

    # B: 估值底部
    if p<10: gates.append("B"); floor=0.30; ban_sell=True
    return {"triggered":gates,"cap":cap,"floor":floor,"ban_sell":ban_sell}

# ============================================================
# 仓位管理
# ============================================================

def score_to_pos(score):
    if score>=75: return 0.80
    elif score>=60: return 0.675
    elif score>=45: return 0.525
    elif score>=30: return 0.325
    else: return 0.10

def target_weight(code, score, gates, ind, weeks60, gold_ok):
    w = score_to_pos(score)
    w = min(w, gates["cap"]); w = max(w, gates["floor"])
    if "B" in gates["triggered"]:
        trend_ok = (ind["ma5"] and ind["ma10"] and ind["ma5"]>ind["ma10"])
        surge_ok = (ind["chg5"] and ind["chg5"]>3 and ind["vol_ratio"] and ind["vol_ratio"]>1.2)
        if not trend_ok and not surge_ok: w = min(w, 0.15)
    w = min(w, MAX_SINGLE)
    if ETF_POOL[code]["type"]=="commodity" and not gold_ok: w = max(w, GOLD_MIN)
    return w

def bull_neutral(weeks60):
    if sum(1 for w in weeks60.values() if w>=8) >= 2: return 0.65
    return POS_NEUTRAL

# ============================================================
# 持仓 (新增硬止损+回撤监控+GateD冷却)
# ============================================================

class Portfolio:
    def __init__(self, cash, holdings=None):
        self.cash = cash; self.holdings = holdings or {}; self.trades = []
        self.peak_nav = cash
        self.gated_codes = {}  # {code: date} GateD清仓日期(用于30天冷却)
        self.gated_acct_cooldown = None  # 全账户冷却截止日期
        self.consecutive_gates = []  # [(date, code)] 15日内GateD记录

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
        else: self.holdings[code]={"shares":shares,"cost":price,"buy_date":date_str}
        self.trades.append({"date":date_str,"code":code,"dir":"BUY","shares":shares,"price":price,"amount":cost,"reason":reason})
        return shares

    def sell(self, code, shares, price, date_str, reason=""):
        if code not in self.holdings: return 0
        if self.holdings[code]["shares"] < shares: shares = self.holdings[code]["shares"]
        if shares<=0: return 0
        proceeds = shares*price; self.cash += proceeds
        self.holdings[code]["shares"] -= shares
        if self.holdings[code]["shares"]<=0: del self.holdings[code]
        self.trades.append({"date":date_str,"code":code,"dir":"SELL","shares":shares,"price":price,"amount":proceeds,"reason":reason})
        return shares

    def check_hard_stop(self, prices, date_str):
        """硬止损检查: -12%预警半仓, -15%全清"""
        for code in list(self.holdings.keys()):
            if code not in prices: continue
            cost = self.holdings[code]["cost"]
            current = prices[code]
            pnl = (current - cost) / cost
            if pnl <= HARD_STOP_CLEAR:
                sh = self.holdings[code]["shares"]
                self.sell(code, sh, current, date_str, f"硬止损-15%: {pnl*100:.1f}%")
                self.gated_codes[code] = date_str
                print(f"  [{date_str}] 硬止损全清 {ETF_POOL[code]['name']} {sh}股 ({pnl*100:.1f}%)")
            elif pnl <= HARD_STOP_WARN:
                if self.holdings[code]["shares"] >= 200:
                    half = self.holdings[code]["shares"] // 200 * 100
                    if half > 0:
                        self.sell(code, half, current, date_str, f"硬止损预警-12%: {pnl*100:.1f}%")
                        print(f"  [{date_str}] 硬止损预警 {ETF_POOL[code]['name']} -{half}股 ({pnl*100:.1f}%)")

    def check_drawdown(self, nav, date_str, prices):
        """组合回撤监控: -15%预警, -18%强制减仓"""
        self.peak_nav = max(self.peak_nav, nav)
        if self.peak_nav <= 0: return
        dd = (self.peak_nav - nav) / self.peak_nav
        if dd < 0.05: return  # 忽略<5%的微小波动
        if dd >= DD_FORCE:
            # 强制清仓至空仓
            for code in list(self.holdings.keys()):
                if code in prices:
                    self.sell(code, self.holdings[code]["shares"], prices[code], date_str, f"组合回撤熔断-18%: {dd*100:.1f}%")
            print(f"  [{date_str}] !!组合回撤熔断!! {dd*100:.1f}% 全账户清仓")
        elif dd >= DD_WARN:
            # 预警减仓至50%
            target_ratio = 0.30
            for code in list(self.holdings.keys()):
                if code in prices:
                    cur_val = self.holdings[code]["shares"] * prices[code]
                    if cur_val/nav > target_ratio * MAX_SINGLE:
                        excess = cur_val - target_ratio * MAX_SINGLE * nav
                        if excess > 500:
                            sh = int(excess/prices[code]/100)*100
                            if sh>0: self.sell(code, sh, prices[code], date_str, f"组合回撤预警-15%: {dd*100:.1f}%")

    def can_buy_code(self, code, date_str):
        """检查是否允许买入: GateD冷却+全账户冷却"""
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        # ETF级30天冷却
        if code in self.gated_codes:
            gd = datetime.strptime(self.gated_codes[code], "%Y-%m-%d")
            if (dt-gd).days < GATED_COOLDOWN_ETF: return False
        # 全账户10天冷却
        if self.gated_acct_cooldown:
            if dt <= self.gated_acct_cooldown: return False
        return True

    def record_gated(self, code, date_str):
        """记录GateD触发，管理冷却期"""
        self.gated_codes[code] = date_str
        self.consecutive_gates.append((date_str, code))
        # 清理15天前的记录
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        self.consecutive_gates = [(d,c) for d,c in self.consecutive_gates if (dt-datetime.strptime(d,"%Y-%m-%d")).days <= 15]
        # 15日内≥2次 → 全账户冷却
        if len(self.consecutive_gates) >= 2:
            self.gated_acct_cooldown = dt + __import__('datetime').timedelta(days=GATED_COOLDOWN_ACCT)
            print(f"  [{date_str}] !!连续GateD冷却!! 全账户禁止新开仓至 {self.gated_acct_cooldown.strftime('%Y-%m-%d')}")

    def to_dict(self):
        return {"cash":self.cash,"holdings":{c:{"shares":h["shares"],"cost":h["cost"]} for c,h in self.holdings.items()}}

# ============================================================
# 年度模拟 (四层频率版)
# ============================================================

def run_year(year, start_pf, all_data):
    print(f"\n{'='*60}\n  v3.4 {year}年 四层频率模拟\n{'='*60}")
    all_dates = set()
    for code, recs in all_data.items():
        for r in recs:
            if r["date"].startswith(str(year)): all_dates.add(r["date"])
    tdays = sorted(all_dates)
    print(f"  交易日: {len(tdays)} 天")
    if not tdays: return start_pf, {}

    pf = Portfolio(cash=start_pf["cash"], holdings=start_pf.get("holdings",{}))
    # 初始化peak_nav为完整净值(含继承持仓)
    init_nav = pf.cash + sum(h["shares"]*h.get("price",h["cost"]) for h in pf.holdings.values())
    pf.peak_nav = max(pf.cash, init_nav)
    weeks60 = {}; recent_buys = {}; last_sell={}; last_buy={}; gold_ok=False
    year_nav = []; monthly = []
    last_friday_scores = {}  # 最近一个周五的评分
    prev_ext_risk = None

    # 重置GateD追踪器
    global gate_tracker
    gate_tracker = GateTracker()

    for di, date_str in enumerate(tdays):
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        is_fri = (dt.weekday()==4)
        is_mon_first = (di==0 or tdays[di-1][:7] != date_str[:7])

        # --- 拉取数据 ---
        prices={}; indicators={}
        for code, recs in all_data.items():
            if date_str < ETF_POOL[code]["available"]: continue
            idx=-1; rec=None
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
        ext_risk = get_ext_risk(date_str)

        # ============================================================
        # 第1层: 每日监控 (闸门扫描+止损+回撤 — 不评分不调仓)
        # ============================================================

        # GateD日线检测+双日确认
        for code, ind in indicators.items():
            if gate_tracker.check_d(code, ind, date_str):
                # GateD确认! 立即清仓
                if code in pf.holdings:
                    sh = pf.holdings[code]["shares"]
                    pf.sell(code, sh, ind["close"], date_str, f"GateD确认: 破52w低{ind['l52_val']:.3f}")
                    pf.record_gated(code, date_str)
                    print(f"  [{date_str}] GATE-D {ETF_POOL[code]['name']} 全清{sh}股")

        # 硬止损检查 (每日)
        pf.check_hard_stop(prices, date_str)

        # 组合回撤监控 (每日)
        pf.check_drawdown(nav, date_str, prices)

        # 外部风险骤变预警
        if prev_ext_risk is not None and prev_ext_risk - ext_risk >= 2:
            print(f"  [{date_str}] 预警: 外部风险{prev_ext_risk}→{ext_risk}")
            target_ratio = 0.60
            for code in list(pf.holdings.keys()):
                if code in prices and pf.holdings[code]["shares"]*prices[code]/nav > target_ratio*MAX_SINGLE:
                    excess = pf.holdings[code]["shares"]*prices[code] - target_ratio*MAX_SINGLE*nav
                    if excess>500:
                        sh=int(excess/prices[code]/100)*100
                        if sh>0: pf.sell(code,sh,prices[code],date_str,f"外险预警{prev_ext_risk}→{ext_risk}")
        prev_ext_risk = ext_risk

        # ============================================================
        # 第2层: 周度评分 (仅周五 — 完整七维评分+修正)
        # ============================================================
        if is_fri:
            daily_scores = {}
            for code, ind in indicators.items():
                sd = score_all(code, ind, mkt_chg20, date_str)
                ts = sd["raw"]
                ts = apply_fixes(ts, sd, ind, code, date_str)
                gates = check_gates(code, ind, date_str, ext_risk)
                daily_scores[code] = {"score":ts,"detail":sd,"gates":gates,"ind":ind,"threshold":entry_threshold(ind)}
            last_friday_scores = daily_scores

            # 更新连续≥60周计数
            for code, sc in daily_scores.items():
                if sc["score"]>=60: weeks60[code]=weeks60.get(code,0)+1
                else: weeks60[code]=0

        # ============================================================
        # 第3层: 月度决策 (每月首个交易日 — 分批建仓+≤5只上限+冷却)
        # ============================================================
        if is_mon_first and last_friday_scores:
            do_monthly_v34(pf, last_friday_scores, prices, date_str, weeks60, gold_ok,
                          recent_buys, last_sell, last_buy, indicators)

        # ============================================================
        # 第4层: 追高快止 (每日, 使用最近周五的评分)
        # ============================================================
        for code in list(recent_buys.keys()):
            for bi, (bd, bscore, bsh) in enumerate(list(recent_buys.get(code,[]))):
                days = (dt - datetime.strptime(bd,"%Y-%m-%d")).days
                if 0<days<=28 and code in last_friday_scores:
                    if bscore - last_friday_scores[code]["score"] > 15:
                        if code in pf.holdings:
                            half = pf.holdings[code]["shares"]//200*100
                            if half>0:
                                pf.sell(code,half,prices.get(code,0),date_str,
                                        f"追高快止:{bscore:.0f}→{last_friday_scores[code]['score']:.0f}")
                        recent_buys[code].pop(bi)

        # 黄金底仓状态
        if "518880" in pf.holdings and "518880" in prices:
            gv = pf.holdings["518880"]["shares"]*prices["518880"]
            gold_ok = (gv/nav >= GOLD_MIN) if nav>0 else False

        # 月末快照
        if di==len(tdays)-1 or tdays[di+1][:7]!=date_str[:7]:
            pos={}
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
    print(f"  {year}: NAV {final_nav:,.0f} ({ret:+.1f}%) DD -{maxdd:.1f}% trades {len(pf.trades)}")
    return ep, yr

def do_monthly_v34(pf, scores, prices, date_str, weeks60, gold_ok, recent_buys, last_sell, last_buy, indicators):
    """v3.4月度调仓: 分批建仓+≤5只上限+GateD冷却"""
    nav = pf.total_value(prices)
    if nav<=0: return

    # 全账户冷却检查
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    if pf.gated_acct_cooldown and dt <= pf.gated_acct_cooldown:
        return  # 禁止操作

    neutral = bull_neutral(weeks60)

    # 计算目标权重
    targets = {}
    for code, sc in scores.items():
        if code not in prices: continue
        ok = gold_ok if code=="518880" else True
        wp = target_weight(code, sc["score"], sc["gates"], sc["ind"], weeks60.get(code,0), ok)
        if sc["gates"]["cap"]<=0.01: wp=0
        if sc["score"] < sc["threshold"]: wp=0
        targets[code] = wp*nav

    current = {c: pf.holdings[c]["shares"]*prices[c] if c in pf.holdings else 0 for c in targets}

    # 排序: 先处理卖出(负差额)，再处理买入(正差额)
    diffs = [(c, targets[c]-current[c], prices[c]) for c in targets if abs(targets[c]-current[c])>500]
    diffs.sort(key=lambda x: x[1])

    # === 卖出 (不受上限限制) ===
    for code, diff, price in diffs:
        if diff >= 0: continue
        if abs(diff)<500: continue
        sh = int(abs(diff)/price/100)*100
        if sh<=0: continue
        # 冷却检查
        if code in last_sell:
            d = (dt-datetime.strptime(last_sell[code],"%Y-%m-%d")).days
            if d < COOLDOWN: continue
        if scores[code]["gates"]["ban_sell"]: continue
        pf.sell(code, sh, price, date_str, f"月度调仓({scores[code]['score']:.0f}分)")
        last_sell[code] = date_str

    # === 买入 (≤5只上限 + GateD冷却 + 分批) ===
    # 只买得分最高的N只 (扣除GateD冷却中的)
    buy_candidates = [(c, d, p) for c, d, p in diffs if d > 0 and abs(d)>500]
    # GateD冷却过滤
    buy_candidates = [(c,d,p) for c,d,p in buy_candidates if pf.can_buy_code(c, date_str)]

    # 当前持仓数
    current_holding_count = len(pf.holdings)
    available_slots = MAX_HOLDINGS - current_holding_count

    # 按差额排序，优先买差额大的
    buy_candidates.sort(key=lambda x: abs(x[1]), reverse=True)

    for code, diff, price in buy_candidates[:available_slots]:
        if abs(diff)<500: continue
        sh = int(abs(diff)/price/100)*100
        if sh<=0: continue

        # 分批: ≤33%/次 + ≥5日间隔
        max_batch = int(targets[code]*0.33/price/100)*100
        if code in last_buy:
            d = (dt-datetime.strptime(last_buy[code],"%Y-%m-%d")).days
            if d < BATCH_INTERVAL: sh = min(sh, max_batch)
        sh = min(sh, max_batch) if max_batch>0 else sh
        if sh<=0: continue

        actual = pf.buy(code, sh, price, date_str, f"月度调仓({scores[code]['score']:.0f}分)")
        if actual>0:
            last_buy[code]=date_str
            if scores[code]["score"]>=75:
                if code not in recent_buys: recent_buys[code]=[]
                recent_buys[code].append((date_str, scores[code]["score"], actual))

# ============================================================
# 主程序
# ============================================================

def main():
    print("="*60)
    print("  Promise v3.4 四层频率日线回测")
    print("  每日监控 · 周度评分 · 月度决策 · 闸门即时")
    print("="*60)
    print("\n[1/3] 加载数据...")
    all_data = load_all_data()
    if not all_data: print("ERROR:无数据!"); return

    pf_state = {"cash": INITIAL_CAPITAL, "holdings": {}}
    all_results = {}

    for year in range(2019, 2027):
        has = any(any(r["date"].startswith(str(year)) for r in recs) for recs in all_data.values())
        if not has: continue
        pf_state, yr = run_year(year, pf_state, all_data)
        all_results[str(year)] = yr
        rp = os.path.join(OUTPUT_DIR, f"v34回测_{year}.json")
        with open(rp,"w",encoding="utf-8") as f:
            json.dump(yr, f, ensure_ascii=False, indent=2, default=str)
        hstr = ", ".join(f"{ETF_POOL[c]['name']}{h['shares']}股" for c,h in yr["end_holdings"].items()) or "空仓"
        print(f"  -> {year}: {yr['return_pct']:+.1f}% DD-{yr['max_drawdown']:.1f}% [{hstr}]")

    # 全周期报告
    print(f"\n[2/3] 生成报告...")
    lines=["# Promise v3.4 四层频率日线回测 (2019-2026)","",
           "> 每日监控 · 周度评分 · 月度执行 · 闸门即时触发","",
           "## 年度汇总","","|年|年初|年末|收益|最大回撤|交易|年末持仓|",
           "|---|---|---|---|---|---|---|"]
    for y in sorted(all_results.keys()):
        r=all_results[y]
        h=", ".join(f"{ETF_POOL.get(c,{}).get('name',c)}({h['shares']})" for c,h in r["end_holdings"].items()) or "空仓"
        lines.append(f"|{y}|{r['start_nav']:,.0f}|{r['end_nav']:,.0f}|{r['return_pct']:+.1f}%|-{r['max_drawdown']:.1f}%|{len(r['trades'])}|{h}|")

    fy=min(all_results.keys()); ly=max(all_results.keys())
    sn=all_results[fy]["start_nav"]; en=all_results[ly]["end_nav"]
    ny=len(all_results)
    tr=(en/sn-1)*100; cagr=((en/sn)**(1/ny)-1)*100 if ny>0 else 0
    mdd=max(r["max_drawdown"] for r in all_results.values())
    tt=sum(len(r["trades"]) for r in all_results.values())
    lines+=["","## 关键指标","",f"- 累计: {tr:+.1f}%",f"- 年化: {cagr:+.1f}%",
            f"- 最大回撤: -{mdd:.1f}%",f"- 总交易: {tt}笔",f"- 年均: {tt/ny:.0f}笔"]

    lines+=["","## 交易明细"]
    for y in sorted(all_results.keys()):
        r=all_results[y]
        if not r["trades"]: continue
        lines+=["",f"### {y}年 ({len(r['trades'])}笔)","","|日期|标的|方向|股数|价格|金额|原因|","|---|---|---|---|---|---|---|"]
        for t in r["trades"]:
            nm=ETF_POOL.get(t["code"],{}).get("name",t["code"])
            lines.append(f"|{t['date']}|{nm}|{t['dir']}|{t['shares']}|{t['price']:.3f}|{t['amount']:,.0f}|{t['reason']}|")

    rp=os.path.join(OUTPUT_DIR,"v34四层频率回测报告_2019-2026.md")
    with open(rp,"w",encoding="utf-8") as f: f.write("\n".join(lines))
    print(f"  -> {rp}")
    print(f"\n[3/3] 完成!")

if __name__=="__main__":
    main()
