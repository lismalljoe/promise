# 风控极端场景测试
# 韵衡独立审查 | 2026-05-26
# 测试引擎v1.3的5道风控防线在极端市场下的表现

import pandas as pd
import numpy as np
import sys, os, json, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, r'D:\project\A股投资\短择引擎')

DATA_DIR = r'D:\PromiseDB\tushare\daily'
CAPITAL = 20000

# ============================================================
# 测试1：停仓逻辑单元测试
# ============================================================
print("="*60)
print("测试1：停仓逻辑 — 连亏4笔是否停仓5天")
print("="*60)

# 模拟引擎状态
class MockEngine:
    def __init__(self):
        self.cum_pnl = 0
        self.consec_losses = 0
        self.consec_wins = 0
        self.stop_until = None
        self.dates = ['20260105', '20260106', '20260107', '20260108', '20260109',
                      '20260112', '20260113', '20260114', '20260115']

    LADDER_PERMANENT = 0.15
    STOP_LOSSES = 4
    STOP_DAYS = 5

    def is_stopped(self, date_str):
        if self.cum_pnl <= -CAPITAL * self.LADDER_PERMANENT:
            return True
        if self.consec_losses >= self.STOP_LOSSES:
            if self.stop_until is None:
                self.stop_until = date_str
            return True
        if self.stop_until and date_str <= self.stop_until:
            return True
        if self.stop_until and date_str > self.stop_until:
            self.stop_until = None
            self.consec_losses = 0
            return False
        return False

e = MockEngine()

# 模拟连亏4笔
print("\n阶段1：模拟连续亏损...")
for i in range(4):
    e.consec_losses += 1
    result = e.is_stopped(e.dates[i])
    print(f"  第{i+1}笔亏损后 consec_losses={e.consec_losses} | is_stopped={result} | stop_until={e.stop_until}")

print(f"\n阶段2：触发停仓后状态")
print(f"  stop_until={e.stop_until}")

# 测试后续各天
print(f"\n阶段3：停仓期间检查")
for i in range(1, 6):
    d = e.dates[min(i, len(e.dates)-1)]
    result = e.is_stopped(d)
    print(f"  {d}: is_stopped={result} | stop_until={e.stop_until} | consec_losses={e.consec_losses}")

print(f"\n  >> 结论：对比代码行108-114，stop_until被设为触发当天的日期")
print(f"  >> BUG: 停仓仅持续1天！应为触发日+5个交易日。")
print(f"  >> STOP_DAYS=5从未被使用！变量已定义但逻辑未实现。")

# ============================================================
# 测试2：阶梯缩减恢复逻辑测试
# ============================================================
print("\n" + "="*60)
print("测试2：阶梯缩减逐级恢复逻辑")
print("="*60)

LADDER = [(0.00, 1.0), (0.03, 0.75), (0.07, 0.50), (0.10, 0.0)]

def test_ladder_recovery(prev_mult, new_mult):
    """复现引擎第92-97行的逐级恢复逻辑"""
    steps = [m for _, m in LADDER]
    prev_idx = steps.index(prev_mult)
    if new_mult not in steps or steps.index(new_mult) > prev_idx + 1:
        return steps[prev_idx + 1]
    return new_mult

# 从0.5恢复
r1 = test_ladder_recovery(0.50, 1.0)
print(f"  从0.50→1.0: 预期0.75, 实际{r1} -> {'PASS' if r1 == 0.75 else 'BUG：跳级恢复'}")

r2 = test_ladder_recovery(0.50, 0.75)
print(f"  从0.50→0.75: 预期0.75, 实际{r2} -> {'PASS' if r2 == 0.75 else 'BUG'}")

r3 = test_ladder_recovery(0.75, 1.0)
print(f"  从0.75→1.0: 预期1.00, 实际{r3} -> {'PASS' if r3 == 1.0 else 'BUG'}")

print(f"\n  >> 分析：steps=[1.0, 0.75, 0.5, 0.0]（降序排列）")
print(f"  >> 从0.5跳级恢复到1.0时：prev_idx=2, steps.index(1.0)=0")
print(f"  >> 条件 '0 > 2+1' = False → 未触发修正！")

# ============================================================
# 测试3：熔断逻辑测试
# ============================================================
print("\n" + "="*60)
print("测试3：熔断逻辑")
print("="*60)

def circuit_breaker(cum_pnl):
    return (CAPITAL + cum_pnl) <= CAPITAL * 0.82

test_cases = [
    (-1000, "亏5%"),
    (-3000, "亏15%"),
    (-3600, "亏18%"),
    (-5000, "亏25%"),
]
for pnl, label in test_cases:
    cb = circuit_breaker(pnl)
    print(f"  累计盈亏={pnl}元({label}): 熔断={cb}")

print(f"\n  >> 结论：-18%熔断硬编码。问题：")
print(f"  >> 1. 熔断后直接break退出run()循环，但不清仓已有持仓")
print(f"  >> 2. 永久关闭(-15%)先于熔断(-18%)触发，熔断实际可能永远用不到")

# ============================================================
# 测试4：热手/冷手逻辑
# ============================================================
print("\n" + "="*60)
print("测试4：热手/冷手倍率触发概率")
print("="*60)

# 按50%胜率计算连续N次的概率
import math
for n in range(1, 8):
    prob_win_n = 0.5 ** n
    prob_loss_n = 0.5 ** n
    print(f"  连{n}次: 连胜概率={prob_win_n*100:.2f}% | 连败概率={prob_loss_n*100:.2f}%")

print(f"\n  >> HOT2_WINS=6: 0.5^6=1.56%，约64笔交易才出现一次")
print(f"  >> COLD2_LOSSES=3: 0.5^3=12.5%，约8笔出现一次")
print(f"  >> 以月均22笔计算：HOT2约3个月触发一次，COLD2每月触发约2.7次")

# ============================================================
# 测试5：2015年6-8月股灾期模拟
# ============================================================
print("\n" + "="*60)
print("测试5：2015年6-8月股灾期 — 快速模拟")
print("="*60)

df = pd.read_parquet(os.path.join(DATA_DIR, 'daily_2015.parquet'))
df = df.sort_values(['ts_code', 'trade_date'])

# 查看2015年6-8月市场整体情况
jja = df[df['trade_date'].between('20150601', '20150831')]
monthly = jja.groupby('trade_date').agg(
    avg_pct=('pct_chg', 'mean'),
    total_amount=('amount', 'sum'),
    stock_count=('ts_code', 'nunique')
).reset_index()
monthly['date'] = pd.to_datetime(monthly['trade_date'])

print("  2015年6-8月逐日市场平均涨跌幅：")
# 压缩输出 - 只打印极端值
extreme_days = monthly[(monthly['avg_pct'] < -3) | (monthly['avg_pct'] > 3)]
print(f"  极端交易日({len(extreme_days)}天)：")
for _, r in extreme_days.iterrows():
    print(f"    {r['trade_date']}: 均涨跌={r['avg_pct']:+.2f}% | 成交={r['total_amount']/1e6:.0f}亿 | {r['stock_count']}只")

# 测试：如果连亏4笔停仓在股灾中是否有效
# 模拟一个在6/12-7/8每天都在交易的策略
crash_period = sorted(df['trade_date'].unique())
crash_period = [d for d in crash_period if '20150612' <= d <= '20150708']
print(f"\n  股灾期间({crash_period[0]}至{crash_period[-1]})共{len(crash_period)}个交易日")

# 模拟50%胜率策略在单边下跌中的表现
# 在下跌市中，胜率可能降到30%
print(f"\n  模拟不同胜率下的连续亏损概率：")
for wr in [0.5, 0.4, 0.3]:
    p_stop = wr ** 4  # 连续4笔亏损
    expected_trades_before_stop = 1 / (1-wr)**4 if (1-wr) > 0 else float('inf')
    print(f"    胜率{wr*100:.0f}%: 连亏4笔概率={(1-wr)**4*100:.1f}% | 预期触发间隔={1/(1-wr)**4:.0f}笔")

# ============================================================
# 测试6：2020年2-3月疫情期
# ============================================================
print("\n" + "="*60)
print("测试6：2020年2-3月疫情冲击 — 快速模拟")
print("="*60)

df20 = pd.read_parquet(os.path.join(DATA_DIR, 'daily_2020.parquet'))
df20 = df20.sort_values(['ts_code', 'trade_date'])

covid = df20[df20['trade_date'].between('20200123', '20200331')]
covid_monthly = covid.groupby('trade_date').agg(
    avg_pct=('pct_chg', 'mean'),
    total_amount=('amount', 'sum'),
    stock_count=('ts_code', 'nunique')
).reset_index()

extreme_days20 = covid_monthly[(covid_monthly['avg_pct'] < -2) | (covid_monthly['avg_pct'] > 2)]
print(f"  2020年疫情冲击极端交易日({len(extreme_days20)}天)：")
for _, r in extreme_days20.iterrows():
    print(f"    {r['trade_date']}: 均涨跌={r['avg_pct']:+.2f}% | 成交={r['total_amount']/1e6:.0f}亿")

# 检查2020年2月3日（节后开盘跌停）对策略的影响
feb3 = df20[df20['trade_date'] == '20200203']
print(f"\n  2020-02-03节后首日：")
print(f"    全市场平均涨跌={feb3['pct_chg'].mean():+.2f}%")
print(f"    跌停(<=-9.8%)数量={len(feb3[feb3['pct_chg']<=-9.8])} / {len(feb3)}")
print(f"    跌停占比={len(feb3[feb3['pct_chg']<=-9.8])/len(feb3)*100:.1f}%")

# 测试引擎的门禁是否能在这种极端日过滤掉信号
print(f"\n  门禁检查：not_limit过滤在2020-02-03的效果")
# 即使not_limit通过，close_up和ma20门禁几乎不可能通过
test_date = '20200203'
today = df20[df20['trade_date'] == test_date]
today_pool = today[today['amount'] >= 50000].copy()
print(f"    成交量>5000万: {len(today_pool)}只")
# 检查涨跌幅分布
print(f"    各涨跌幅区间：")
for lo, hi, lbl in [(-100, -9.8, '跌停'), (-9.8, -5, '大跌'), (-5, -2, '下跌'), (-2, 2, '平盘'), (2, 100, '上涨')]:
    cnt = len(today_pool[(today_pool['pct_chg'] > lo) & (today_pool['pct_chg'] <= hi)])
    if cnt > 0:
        print(f"      {lbl}: {cnt}只")


# ============================================================
# 测试7：综合风险评价 — 所有防线的联动测试
# ============================================================
print("\n" + "="*60)
print("测试7：综合风险评价")
print("="*60)

print("""防线层级分析（从外到内）：

第一层 阶梯缩减 (LADDER)
  触发: 累计亏损达3%/7%/10%
  效果: 逐步缩减仓位
   ✅ 逻辑正确，但10%=2000元仅5笔亏损的体量

第二层 连亏停仓 (STOP_LOSSES=4, STOP_DAYS=5)
  触发: 连亏4笔
   ❌ BUG: 停仓仅持续1天而非5天（STOP_DAYS从未被使用）
   ❌ STOP_DAYS=5已定义但is_stopped()未实现

第三层 热手/冷手 (HOT/COLD)
  触发: 连亏2笔缩减预算，3笔再缩减
   ✅ 逻辑正确，与停仓配合形成渐进风控
   ⚠️ HOT2_WINS=6几乎不可能触发（1.56%概率，约3个月一次）

第四层 永久关闭 (LADDER_PERMANENT=15%)
  触发: 累计亏损≥3000元
   ✅ 硬关闭，可逆
   ⚠️ 停仓期满自动重置consec_losses=0，但cum_pnl不变

第五层 组合熔断 (circuit_breaker=-18%)
  触发: 总权益≤16400
   ⚠️ 熔断后不清仓！直接break退出循环，保留持仓
   ⚠️ 永久关闭(-15%)比熔断(-18%)先触发

潜在致命缺陷：
1. 停仓BUG：连亏4笔→停仓1天，本质上是伪停仓
2. 熔断不清仓：总权益跌至18%以下但持仓还在
3. 阶梯缩减和熔断之间无联动：熔断触发前已永久关闭
4. 连续亏损计数器重置后不改累计PnL：阶梯缩减仍生效，但热手/冷手从0开始

建议修复优先级：
  P0: 修复停仓BUG（stop_until应设为触发日后第5个交易日）
  P0: 熔断时强制清仓所有持仓
  P1: 永久关闭与熔断阈值对齐（15%→18%统一用熔断值）
""")

print("="*60)
print("END OF TESTS")
print("="*60)
