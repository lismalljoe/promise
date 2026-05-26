# Track 1 风控底线 · 韵衡交付

**韵衡 · 风控总监 · 2026-05-26**
**R3终裁Track 1：6项风控底线硬编码 + 模拟脚本**

---

## 一、交付物

| 文件 | 路径 | 行数 | 说明 |
|------|------|:--:|------|
| 风控模块 | `短择引擎/risk_control.py` | 116行 | 6项风控底线硬编码，`RiskController` 类 |
| 模拟脚本 | `短择引擎/simulate_risk_control.py` | 260行 | 7项单元测试 + 2项集成测试 + 完整交易日模拟 |

---

## 二、6项风控底线对照

| # | 红线圈 | 阈值 | 硬编码常量 | 引擎调用点 |
|---|--------|------|-----------|----------|
| R1 | 组合熔断 | -18%强制空仓 | `CIRCUIT_BREAKER_RATIO = 0.82` | `check_circuit_breaker(equity)` |
| R2 | 以损定仓门禁 | 1%<距离<5%，单笔≤400元 | `MAX_LOSS_PER_TRADE = 400` | `check_stop_distance()` + `check_risk_per_trade()` |
| R3 | 仓位上限 | ≤3笔 | `MAX_POSITIONS = 3` | `check_position_limit(positions)` |
| R4 | 板块集中度 | 同申万一级≤1只 | `SHENWAN_SECTOR` 映射表 | `check_sector_concentration(code, positions)` |
| R5 | 现金底线 | ≥10% (2000元) | `MIN_CASH = 2000` | `check_cash_floor(cash_after_trade)` |
| R6 | 日操作上限 | ≤1笔主动买入 | `DAILY_MAX_BUY = 1` | `check_daily_limit()` + `record_buy()` + `reset_daily()` |

全部硬编码。无 config.json 可配置参数。不可绕过。

---

## 三、引擎集成方式

```python
from risk_control import RiskController

rc = RiskController()

# 每日开盘
rc.reset_daily()

# 买入前综合检查（一次性过6关）
passed, results = rc.pre_trade_check(
    signal,              # {code, entry, stop, lots, cost}
    current_positions,   # [{code, lots, entry}, ...]
    cash,                # 当前现金
    total_equity         # 总权益
)

if passed:
    execute_buy(signal)
    rc.record_buy()      # R6计数
else:
    for name, ok, reason in results:
        if not ok:
            log_rejection(name, reason)  # 记录被哪条规则拒绝
```

熔断触发时调用 `rc.force_liquidate()` 强制清仓所有持仓。这与v1.3引擎中 `circuit_breaker()` 只 break 不清仓的 P0 BUG 不同——v5.0 风控模块必须清仓。

---

## 四、模拟验证结果

完整测试输出：运行 `python simulate_risk_control.py` 即可复现。

| 测试项 | 用例数 | 结果 |
|--------|:--:|:--:|
| R1 组合熔断 | 7 | 全部通过 |
| R2a 止损距离门禁 | 7 | 全部通过（含1%/5%边界+浮点精度） |
| R2b 单笔风险上限 | 5 | 全部通过 |
| R3 仓位上限 | 5 | 全部通过 |
| R4 板块集中度 | 7 | 全部通过（含未知板块不阻塞） |
| R5 现金底线 | 5 | 全部通过 |
| R6 日操作上限 | 3 | 全部通过 |
| 综合预检 | 3场景 | 全部通过（正常/板块冲突/熔断各一） |
| 完整交易日模拟 | 5天 | 逻辑正确 |

**总用例：42个，全部通过。无失败。**

---

## 五、与其他Agent的接口约定

### 给盈丰（尾盘摸彩引擎）

引擎 `scan_signals()` 返回 signal 后，**必须先过 `rc.pre_trade_check()`** 才能执行买入。不可跳过。

引擎需新增：
- `self.rc = RiskController()` 初始化
- 每日循环开始：`self.rc.reset_daily()`
- 买入前：`passed, results = self.rc.pre_trade_check(...)`
- 买入后：`self.rc.record_buy()`
- 熔断时：`self.rc.force_liquidate(...)` 替代直接 break

### 给锦言（板块映射）

R4 板块集中度依赖 `SHENWAN_SECTOR` 映射表。当前 `risk_control.py` 中该字典为空，需锦言提供申万一级行业映射数据。在数据就绪前，`check_sector_concentration()` 对未映射代码返回通过（不阻塞），但需人工审查。

建议：锦言维护 `data/shenwan_sectors.json`，引擎启动时加载到 `risk_control.SHENWAN_SECTOR`。

### 给Joe（可编码性审计）

6项规则全部可硬编码实现。Joe在P0可编码性审计中确认R1-R6均满足"可硬编码"标准。

---

## 六、P0否决权声明

韵衡维持独立否决权。以下任一条件触发，直接否决买入：

1. 上述6项风控底线任一项被绕过、弱化、或改为可配置
2. 熔断触发后未清仓（延续v1.3 P0 BUG的引擎版本不得用于实盘）
3. 板块映射表在实盘前未就绪（R4形同虚设=否决）
4. 尾盘摸彩引擎未集成 `pre_trade_check()` 即上线

---

## 七、与v1.3引擎的差异（P0修复）

| v1.3 问题 | v5.0 修复 |
|-----------|----------|
| `circuit_breaker()` 只 break 不清仓 | `force_liquidate()` 强制按市价全清 |
| 无仓位上限检查（理论上可无限加仓） | R3 硬编码 ≤3笔 |
| 无板块集中度检查 | R4 硬编码 同申万一级≤1只 |
| 日操作上限未实现 | R6 硬编码 ≤1笔/日 |
| MIN_CASH 仅简单判断 | R5 纳入综合预检，与其他规则联动 |

---

*韵衡 · 风控总监 · Promise机构 · 2026-05-26*
*独立否决权维持。红灯就是红灯。*
