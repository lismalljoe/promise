# 工具评估：vibe-trading MCP 接入 — 风控影响

**韵衡 · 风控总监 · 2026-05-26**
**评估对象**：`vibe-trading-ai` v0.1.8 (HKUDS, MIT) — 已安装在本地 Python 环境

---

## 前置声明

本次评估基于对已安装包的**源码级审计**。本人逐项检查了：
- `src/factors/zoo/gtja191/alpha_001.py` 至 `alpha_191.py`（191个独立源码文件）
- `backtest/engines/china_a.py`（A股引擎交易规则与风控假设）
- `mcp_server.py`（MCP工具接口与数据传输边界）
- `pyproject.toml`（依赖链 ~40项）
- RECORD 文件（包文件清单）

以下结论基于代码实证，非二手描述。

---

## 一、不可监测即不可碰（红线圈#13）— 透明度审计

### 1.1 因子计算透明度

**审计结论：完全透明。通过 #13。**

| 审计维度 | 发现 | 证据 |
|---------|------|------|
| 因子源码 | 191个因子各自独立 `.py` 文件，平均 ~50行 | `alpha_001.py` 含公式 LaTeX + numpy 实现 |
| 公式可验证性 | 每个因子 `__alpha_meta__` 含 `formula_latex`、所需列名、最小预热条数 | 可对照 2014 国泰君安研报复核 |
| 计算依赖 | 仅 numpy + pandas + 15个基础算子（rank/ts_corr/safe_div 等） | `src/factors/base.py` 纯 Python |
| 数据输入 | panel dict → pandas DataFrame，本地计算 | 无网络调用 |
| 黑盒深度 | **极浅**。没有 C 扩展、没有闭源 DLL、没有远程 API | 全部 `.py` 文件直接可读 |

**对比 Promise 自建5因子**：
- Promise 5因子：源码在 `tail_scalp_engine.py` `scan_signals()` 中，逻辑自创，无外部对照
- vibe-trading 452因子：每因子有公开学术出处 + LaTeX 公式 + 开源代码 + 8年样本外验证

**透明度结论**：vibe-trading 的因子代码**比 Promise 自建5因子更透明**。promise 的5因子是无外部对照的自创简化版，vibe 的452因子是公开发表公式的标准化实现。

### 1.2 回测引擎透明度

**审计结论：完全透明。通过 #13。**

`backtest/engines/china_a.py` 源码清晰地定义了：
- T+1 规则（`can_execute` 阻止当日买入同日卖出）
- 做空禁止（`direction == -1 → False`）
- 涨跌停限制（±10% 主板 / ±20% 科创创业 / ±5% ST）
- 手续费模型（佣金万2.5最低5元 + 印花税万5卖出 + 过户费万0.1）
- 滑点默认 0.1%（`slippage_rate: 0.001`）

全部可读。无黑盒。

### 1.3 MCP 数据传输边界

**审计结论：全部本地。通过 #13。**

- MCP 传输：`stdio`（默认）或 `SSE`（本地 Web），不向外发送数据
- Tushare token：存储在本地 `.env` 中
- 数据加载：本地 Tushare / AKShare / yfinance API 调用，不经过 HKU 服务器
- 已安装的依赖中包含硬化过的 sandbox 边界（文件读取白名单、shell 工具默认关闭）

**风控确认**：vibe-trading 不向外部传输 Promise 的任何数据。因子计算、回测、分析全部在本地完成。

---

## 二、外部依赖风险

### 2.1 依赖链审计

| 类别 | 数量 | 风控关注 | 评级 |
|------|:--:|------|:--:|
| 数据处理 | numpy, pandas, duckdb, scipy, scikit-learn | 成熟稳定 | 低风险 |
| 数据源 | tushare, akshare, yfinance, ccxt | Tushare需token（我们已有）；AKShare+yfinance免费免token | 低风险 |
| Web框架 | fastapi, uvicorn, fastmcp | 默认 localhost:8899，非公网暴露 | 低风险 |
| LLM框架 | langchain, langgraph, langchain-openai | vibe-trading内部AI agent用，Promise不调用这层 | **可剥离** |
| 文档生成 | weasyprint, python-docx, python-pptx | Shadow Account报告生成用 | 不相关 |
| 交易所 | ccxt, okx, pyharmonics, smartmoneyconcepts | 加密/期货市场 — Promise红线#3禁止衍生品 | **禁用** |

### 2.2 风控分级接入方案

基于依赖链审计，韵衡建议按**三层安全边界**接入：

```
安全边界 1（自由使用）:
  src/factors/zoo/gtja191/  — 因子公式（纯numpy/pandas，无外部调用）
  src/factors/factor_analysis_core.py — IC/IR分析
  数据加载器 tushare.py — 复用我们的Tushare token

安全边界 2（条件使用，需独立复算验证）:
  backtest/engines/  — 回测引擎（风控假设与Promise不一致，见第三节）
  backtest/optimizers/ — 组合优化（MVO/RP/BL，替代R5仓位管理需全链审批）

安全边界 3（禁止使用）:
  期权/期货/外汇/加密货币引擎 — 红线#3禁止衍生品
  langchain/langgraph LLM agent — 与Promise 4+1 Agent体系冲突且不可审计
```

### 2.3 依赖链断供风险

| 场景 | 影响 | 缓解 |
|------|------|------|
| vibe-trading 停更 | 因子公式已本地化（`.py` 文件），可独立维护 | 低风险 |
| Tushare API 变更 | vibe 和 Promise 同受影响，同修复 | 共享风险 |
| duckdb 不兼容更新 | 仅影响 vibe 的数据加载，不影响 Promise 引擎 | 可隔离 |
| pip 依赖链投毒 | 锁定版本号 + 定期 `pip list --outdated` 审计 | 标准运维 |

---

## 三、与我方风控体系的一致性对比

### 3.1 风控假设逐项对照

这是本次审计的核心发现。

| 风控规则 | Promise (硬编码) | vibe-trading A股引擎 | 一致性 |
|---------|:--:|------|:--:|
| 以损定仓 | 400元/笔 (2%) | **无**（使用 MVO/RP 等组合权重） | ❌ 不一致 |
| 止损距离门禁 | 1%-5% | **无** | ❌ 不一致 |
| 仓位上限 | ≤3笔 | **无**（无笔数约束） | ❌ 不一致 |
| 板块集中度 | 同申万一级≤1只 | **无** | ❌ 不一致 |
| 现金底线 | ≥10% (2000元) | **无** | ❌ 不一致 |
| 日操作上限 | ≤1笔买入 | **无** | ❌ 不一致 |
| 组合熔断 | -18%强制清仓 | **-15%关闭**（仅不再开仓，不清已有持仓） | ⚠️ 接近但不同 |
| 热手/冷手 | 连亏缩预算 | **无** | ❌ 不一致 |
| T+1 | ✓ | ✓ | ✅ 一致 |
| 禁止做空 | ✓ | ✓ | ✅ 一致 |
| 涨跌停限制 | 门禁 not_limit 过滤 | ✓ | ✅ 一致 |
| 手续费模型 | 未建模 | 万2.5+万5印花+万0.1过户 | ⚠️ vibe更精确 |

### 3.2 核心风险：回测结果不可直接用于 Promise 决策

```
vibe-trading 的 A 股回测：
  无单笔亏损上限 → 回测可满仓单票 → 收益虚高
  无组合熔断 → 回测可扛过-25% → 回撤虚低
  无板块集中度 → 回测可同板块3只 → 相关性风险被低估
  
Promise 实盘：
  每笔≤400元风险 → 手数受约束
  -18%熔断 → 极端市场不会血亏
  同板块≤1只 → 分散度更高
```

**结论**：如果用 vibe-trading 回测验证 Promise 策略（不嵌入我们的6项风控规则），回测结果将是**系统性乐观偏差**——收益高估、回撤低估、最大亏损低估。

### 3.3 那 vibe-trading 的因子分析还能不能用？

**能用。但需严格限定用途。**

因子的 IC/IR 分析不依赖回测引擎的风控假设——它只衡量因子值与未来收益的相关性。因子好不好，和事后用多大的仓位去买是两件事。

```
因子研究（安全）:
  alpha bench → IC/IR → 因子排序 → 反馈给 Promise 评分系统
  用途：选品评分环节的因子权重优化

策略回测（不安全）:
  vibe引擎跑回测 → 输出PnL/夏普/回撤 → 用于决策
  风险：回测不含Promise风控 = 结果不可信
```

---

## 四、Shadow Account 风险评估

### 4.1 工作机制

Shadow Account 从交易记录（CSV/Excel/券商导出）提取策略规则 → 在 vibe 引擎回测 → 生成 8 节 HTML/PDF 报告，含：
- 规则违背
- 过早离场
- 错失信号
- 反事实交易

### 4.2 风控评估

| 维度 | 发现 | 风险等级 |
|------|------|:--:|
| 数据隐私 | 交易记录读取本地文件，不上传 | 🟢 低 |
| 策略泄露 | 本地计算，不外传 | 🟢 低 |
| **分析可靠性** | 回测引擎缺少 Promise 风控约束 → 反事实对比**有偏差** | 🔴 高 |
| 误导决策 | "如果你没止损会赚X" 类分析不考虑熔断保护 | 🟡 中 |

### 4.3 韵衡裁定

**Shadow Account 不推荐使用。** 理由不是隐私或安全，而是**分析框架与 Promise 的风控体系不兼容**。Shadow Account 的反事实回测用的是 vibe-trading 的引擎（无单笔亏损限制、无组合熔断），产出的"如果你不卖会怎样"报告在 Promise 语境下是误导性的——因为 Promise 的风控规则本身就是"该卖的时候必须卖"。

---

## 五、独立裁决

### 韵衡裁定：条件性通过。三级风控边界 + 两项硬性禁止。

```
✅ 通过（安全边界1 — 因子研究）:
   gtja191/alpha101 因子库 + IC/IR 分析
   用于：辅助 Promise 因子评分体系的权重优化
   前提：IC Top-10 因子必须在 Promise 自有数据上独立复算验证

⚠️ 条件通过（安全边界2 — 需验证后使用）:
   回测引擎 + 组合优化器
   前提：必须确认 vibe 引擎输出仅作参考，不作为 Promise 实盘决策依据
   组合优化器（MVO/RP/BL）的使用需走 L5 全链审批

❌ 禁止（安全边界3 — 红线冲突）:
   期权/期货/外汇/加密货币引擎 → 红线#3
   vibe-trading 内置 LLM agent → 与 Promise 4+1 Agent 体系冲突
   Shadow Account → 分析框架与 Promise 风控不兼容
```

### 与锦言评估的一致性

| | 锦言 | 韵衡 | 一致？ |
|------|------|------|:--:|
| 因子库用 | 高杠杆接入 | 条件通过 | ✅ |
| 回测引擎用 | 不替代Promise | 不用于决策 | ✅ |
| 组合优化 | 可替代手写 | 需L5全链 | ✅ |
| Shadow Account | 锦上添花 | **禁止使用** | ❌ 韵衡更严 |
| 期权/衍生品 | 不可用 | **禁止使用** | ✅ |

### 韵衡否决权声明

以下情况触发否决权：
1. vibe-trading 回测结果被直接用于 Promise 实盘决策（无风控嵌入）
2. Shadow Account 被用于分析林祖宇的真实交易记录
3. vibe-trading 的期权/期货/加密模块被启用
4. 因子替换（从5因子换为gtja191因子）未走 L5 全链审批

---

*韵衡 · 风控总监 · Promise机构 · 2026-05-26*
*红灯就是红灯。条件性通过不等于无限制使用。*
