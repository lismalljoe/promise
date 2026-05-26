# Joe独立审计：vibe-trading 数据可信度与流程合规

**审计师**：Joe（独立审计）| **日期**：2026-05-26 | **密级**：直送林祖宇
**审计对象**：vibe-trading（PyPI: `vibe-trading-ai`，HKUDS/港大，MIT协议）
**审计范围**：数据溯源、回测引擎一致性、流程合规、工具重叠

---

## 执行摘要

vibe-trading是港大团队开发的开源量化工作台，452因子（含gtja191）+ 7回测引擎 + 6数据源 + 75技能 + 29 swarm预设。**数据溯源：gtja191实现有质量保障但无法逐行验证原始研报（研报本身不可公开获取）。回测引擎：A股数据源与我们一致（Tushare），但实时API拉取 vs 本地parquet快照存在版本差异风险。流程合规：当前评估属于"先学习"阶段，未违规。但安装即跑回测=违规。功能重叠：与现有工具大面积重叠但深度更深，存在替代而非互补关系。**

**综合评分：6.8/10**（可信度7/10 + 流程合规6/10 + 适用性7/10），加权细节见第五章。

---

## 一、数据溯源审计

### 1.1 vibe-trading 架构速览

| 维度 | 详情 |
|------|------|
| **出处** | HKUDS（香港大学数据科学实验室），GitHub: `HKUDS/Vibe-Trading` |
| **许可** | MIT（开源，可商用） |
| **包名** | PyPI: `vibe-trading-ai`，Python ≥3.11 |
| **安装** | `pip install vibe-trading-ai` |
| **版本** | v0.1.8（含Alpha Zoo） |
| **依赖** | pandas, numpy, scipy, scikit-learn, duckdb, langchain/langgraph, fastapi 等 |

### 1.2 gtja191因子实现 vs 国泰君安原始研报

**原始研报**：国泰君安 2014 年《191个短期交易Alpha因子》研究报告。该报告是量化买方/卖方内部研究，全文不公开发行。公开领域流传的主要是因子公式列表（191个公式摘要），而非完整研报。

**vibe-trading实现**：

| 审计维度 | 评估 | 依据 |
|---------|:----:|------|
| **公式保真度** | ⚠️ 无法逐行验证 | 原始研报不可公开获取。公开流传的191公式列表本身可能存在转录错误，vibe-trading的实现在此基础上的二次实现也会继承这些错误 |
| **元数据完整性** | ✅ 每个因子含 `__alpha_meta__` | LaTeX公式、主题标签、适用品种、warmup周期、所需列——全部可审计 |
| **安全防护** | ✅ 三重保障 | AST纯度检验（禁止os/sys/subprocess/socket/eval/exec）+ lookahead sentinel（300行合成面板检测前视偏差）+ pytest-socket（断网测试） |
| **行业对标** | ✅ 多源实现可交叉验证 | gtja191已被多个平台实现：微软Qlib、米筐RiceQuant、聚宽JoinQuant。vibe-trading的实现可以与这些版本交叉验证 |
| **代码可审计性** | ✅ MIT开源，完整源码 | 任何因子公式可逐行追查实现逻辑 |

**关键发现**：gtja191不能声称"与原始研报一致"——因为原始研报不可获取，这是一个无法证实的声明。vibe-trading的README写的是"国泰君安2014年191个短期交易Alpha因子研报实现"——更准确的表述应该是"基于公开流传的191因子公式的实现"。这两者之间至少隔着一层二次转录。

**Joe的判断**：gtja191的实现质量（元数据+安全防护+行业对标）是可信的，但它的权威性受限于一个不可消除的事实——无法与原始研报逐行对照。**建议**：不依赖gtja191的"权威性"，而是将其视为一个因子公式库——用我们的自有Tushare数据验证其信号质量，通过则用，不通过则弃。这符合元规则#0.3（验证后讨论）。

### 1.3 vibe-trading 数据源 vs Promise 数据源

| vibe-trading 数据源 | Promise 当前数据源 | 一致性 | 差异风险 |
|:-------------------|:-----------------|:-----:|---------|
| **Tushare**（A股主数据源） | ✅ Tushare（本地parquet 2010-2025） | **同一数据源** | vibe-trading实时API拉取 vs Promise本地快照。差异来源：复权方式（前复权/后复权/不复权）、数据更新时间、缺失数据处理 |
| **AKShare**（A股回退） | 未使用 | — | AKShare与Tushare在数据口径上存在已知差异（如涨跌幅计算、成交额单位）。如果用AKShare做回退，可能产生不一致 |
| **yfinance**（港美股） | 未使用（Promise不做港美股） | — | 非相关。Promise A股短择 |
| **OKX/CCXT**（加密货币） | 不适用 | — | 非相关 |
| **Futu**（可选） | 未使用 | — | 非相关 |

**关键风险**：即使数据源相同（Tushare），实时API拉取与本地parquet快照的时间差可能导致：
- 同一交易日数据在不同时间点拉取结果不同（后复权调整、数据修正）
- vibe-trading的回测结果与Promise自有回测引擎的结果可能不一致——不是因为策略不同，而是因为数据版本不同

**建议**：如果引入vibe-trading，其回测结果不能直接替代Promise自有回测。两者应作为交叉验证——一致则双重确认，不一致则排查数据源差异。

---

## 二、回测引擎审计

### 2.1 7引擎 vs Promise架构

| vibe-trading引擎 | 标的范围 | Promise是否相关 | 数据源 |
|:----------------|:--------|:-------------:|-------|
| **ChinaA** | A股股票 | ✅ **直接相关** | Tushare/AKShare |
| GlobalEquity | 港美股 | ❌ Promise不做港美股 | yfinance |
| Crypto | 加密货币 | ❌ | OKX/CCXT |
| ChinaFutures | 中国期货 | ❌ Promise不碰衍生品（红线圈#3） | AKShare |
| GlobalFutures | 全球期货 | ❌ | yfinance |
| Forex | 外汇 | ❌ | AKShare |
| Options | 期权 | ❌ Promise不碰衍生品（红线圈#3） | yfinance |

**结论**：7引擎中仅 **ChinaA** 引擎与Promise直接相关。其余6个均不在Promise投资范围。

### 2.2 ChinaA引擎 vs Promise自有引擎

| 对比维度 | vibe-trading ChinaA | Promise尾盘摸彩引擎 v1.2 | 审计判断 |
|---------|:------------------|:-----------------------|:------:|
| **数据源** | Tushare API + AKShare回退 | Tushare本地parquet | 同源但版本可能不同 |
| **回测范围** | 通用型（任意策略） | 专用型（尾盘摸彩） | 互补——vibe-trading可做多策略横向对比 |
| **风控实现** | 通用（无Promise特定红线圈） | 定制（红线圈#1-#37） | vibe-trading不内置Promise红线——需手动配置 |
| **统计验证** | Monte Carlo + Bootstrap CI + Walk-Forward | 无内置统计验证 | vibe-trading的统计层是Promise引擎缺失的能力 |
| **过拟合防护** | Walk-Forward分析（部分） | 无（仅CLAUDE.md文本规定） | vibe-trading有机制但Promise有铁律——需结合用 |
| **交易成本** | 可配置但非默认 | 缺失（P0缺陷，锦言已标记） | vibe-trading体验更好 |

### 2.3 跨引擎一致性风险

**核心问题**：如果用vibe-trading回测同一策略，结果是否与Promise自有引擎一致？

**Johansen测试**（理论推断，未实测）：
1. 数据版本差异（API实时 vs 本地快照）→ 可能导致±1-3%的收益差异
2. 复权方式差异 → 可能导致±2-5%的收益差异
3. 交易成本模型差异 → 可能导致±0.5-1%的年化差异
4. 滑点模型差异 → 未知

**建议**：选一个简单策略（如MA20金叉），同时在两个引擎上跑2019年单年，对比逐笔交易。如果差异>2%——追查根因；如果差异<2%——两引擎可视为"数据源一致导致的一致性"。

---

## 三、流程合规审计

### 3.1 元规则#0 遵守情况

元规则#0: 先学习，后行动。没有输入就没有输出。

```
向外学（业界实践）+ 向内学（历史验证）
  → 消化理解 → 形成认知 → 讨论裁决 → 执行落地
```

**当前阶段判定**：

| 步骤 | 状态 | 说明 |
|------|:--:|------|
| 向外学（了解vibe-trading） | ✅ 执行中 | 本次审计即为"向外学" |
| 向内学（与Promise体系对照） | ✅ 执行中 | 本次审计包含与Promise引擎/数据/流程的全面对比 |
| 消化理解 | ⏳ 未开始 | 需四Agent阅读本审计报告后各自形成独立判断 |
| 形成认知 | ⏳ 未开始 | 需四Agent讨论后达成共识 |
| 讨论裁决 | ⏳ 未开始 | 需莉莉终裁 + 林祖宇审批 |
| 执行落地 | ⏳ 未开始 | 安装/配置/集成 |

**结论**：当前评估活动本身**不违反元规则#0**——它正是"向外学+向内学"步骤。但以下行为将违反：

1. ❌ **未审批即安装** → 违反元规则#0.1（四Agent并行）和#0.4（引擎同步）
2. ❌ **安装后直接用于回测决策** → 违反回测铁律（铁律要求"前半段训练后半段测试"——这意味着需要先验证引擎可靠性，再用于策略评估）
3. ❌ **用vibe-trading替代Promise自有回测** → 违反元规则#0.3（体系修正必须先验证后讨论）

**Joe的判断**：当前我们处于"评估"而非"行动"阶段。合规。但历史上莉莉存在"先行动后补流程"的模式（引擎v1.0→v1.2、Cycle 003跳过审批），Joe将此审计结论作为正式警示：**如果vibe-trading在未经全链审批的情况下被安装并用于回测/实盘，Joe将标记为P0护栏A违规。**

### 3.2 是否需要全链审批？

| 操作 | 审批级别 | 说明 |
|------|:------:|------|
| 阅读文档/理解功能 | 无需审批 | 这是"向外学" |
| 安装pypi包 (`pip install vibe-trading-ai`) | L5（框架修订） | 新工具接入属于"工具/技能升级"——CLAUE.md中定义的杠杆最优先级。但引入新数据源/新引擎属于体系变更，需全链审批。 |
| 用vibe-trading做探索性回测（不替代Promise引擎） | L3（日常操作） | 作为研究工具使用，结果仅供锦言参考 |
| 用vibe-tracing结果做投资决策依据 | L5（框架修订） | 改变了"决策依据的数据源"——这是体系级变更 |
| 用vibe-tracing替代Promise自有引擎 | L5（框架修订） | 改变核心基础设施 |

**Joe建议**：安装算L3（研究工具），但任何回测结果在成为决策依据前必须有Promis自有引擎的独立验证。

### 3.3 是否触发"先行动"？

**当前未触发。** 但需要警惕以下模式（历史先例）：
- Cycle 003: 莉莉在未审批的情况下修改引擎并跑数 → Joe标记P0违规
- tail_scalp_engine: 莉莉在52分钟内独立删除6个核准模块 → Joe标记元规则#0.1严重违反

**Joe正式记录：对接入新工具的流程做出以下硬约束——**
1. 安装pypi包 → 需锦言+Joe评估后、莉莉批准
2. 运行回测 → 需莉莉→林祖宇审批后
3. 回测结果入决策链 → 需全链审批（L5）

---

## 四、工具功能重叠审计

### 4.1 Promise现有投资相关工具清单

| 工具/Skill | 类型 | 核心功能 | 层级 |
|-----------|:---:|---------|:---:|
| **akshare** | MCP/Skill | A股/港股/期货/宏观数据拉取 | 数据层 |
| **longbridge-candlestick** | MCP/Skill | 15种K线形态识别 | 信号层 |
| **longbridge-capital-flow** | MCP/Skill | 个股资金流向（当日） | 信号层 |
| **longbridge-etf-analysis** | MCP/Skill | ETF筛选/跟踪误差/流动性 | 选品层 |
| **longbridge-investment-ideas** | MCP/Skill | 量化+主题选股灵感 | 选品层 |
| **market-pattern** | Skill | K线形态分类识别 | 信号层 |
| **technical-analysis** | Skill | 威科夫/道氏/技术指标 | 分析层 |
| **stock-monitor** | Skill | 7预警规则监控 | 监控层 |
| **backtest-expert** | Skill | 回测方法论指导 | 方法论层 |
| **vectorbt-expert** | Skill | VectorBT回测库专家 | 工具层 |
| **vibe-trading** | Skill/MCP | 全栈量化：因子+回测+数据+技能+swarm | 全栈 |

### 4.2 功能重叠矩阵

| 能力 | vibe-trading | 现有工具 | 重叠度 | 替代/互补 |
|------|:-----------:|---------|:-----:|:------:|
| **A股数据获取** | Tushare + AKShare | akshare（AKShare单源）| **高** | vibe-trading多源+自动回退，更健壮 |
| **K线形态识别** | 内置chart patterns | longbridge-candlestick(15种) + market-pattern | **中高** | longbridge更专注K线，vibe-trading更通用 |
| **技术指标计算** | 内置（75技能含TA） | technical-analysis | **高** | vibe-trading的TA更偏代码化执行，technical-analysis偏方法论指导 |
| **回测执行** | 7引擎（含统计验证） | vectorbt-expert（仅指导）+ backtest-expert（仅方法论）+ 自有引擎 | **极高** | vibe-trading是执行引擎，现有两个skill是"教你用VectorBT"和"回测方法论"——非竞品 |
| **因子库** | 452个预置因子 | **无** | **零重叠** | Promise无自有因子库——这是vibe-trading独有的能力 |
| **选股/选品** | Alpha Zoo批量回测 | longbridge-investment-ideas + longbridge-etf-analysis | **低** | 互补——longbridge偏基本面/ETF，vibe-trading偏量化因子 |
| **监控预警** | 无内置监控 | stock-monitor（7规则）| **零重叠** | stock-monitor是Promise独有——vibe-trading不能替代 |
| **投资委员会模拟** | 29 swarm预设 | Promise 4 Agent体系 | **功能形态重叠** | vibe-trading的"investment_committee" swarm与Promise四Agent在概念上相似，但实现不同 |
| **交易日志分析** | Shadow Account（日志→策略提取→回测→信号） | **无** | **零重叠** | Promise无此能力 |
| **期权分析** | Black-Scholes + Greeks | **无** | — | Promise不碰期权，不相关 |
| **资金流向** | 无当日资金流向 | longbridge-capital-flow | **零重叠** | 互补 |

### 4.3 重叠结论

**vibe-trading不是"又一个工具"——它是一个覆盖Promise现有技术栈的全面超集。** 具体来说：

| 类别 | 判断 |
|------|------|
| **会替代的** | akshare（数据获取）、vectorbt-expert（回测执行指导）——vibe-trading有更完整的内置实现 |
| **可能增强的** | longbridge-candlestick（K线形态）——vibe-trading有更多形态但longbridge更专注 |
| **不会替代的** | stock-monitor（监控预警）、longbridge-etf-analysis（ETF分析）、longbridge-investment-ideas（基本面选股）、backtest-expert（回测方法论） |
| **独有新增** | Alpha Zoo（452因子）、Shadow Account（交易日志分析）、多引擎统计验证（Monte Carlo / Bootstrap CI / Walk-Forward） |

---

## 五、独立审计意见

### 5.1 分维度评分

| 维度 | 评分 | 说明 |
|:---:|:----:|------|
| **数据可信度** | 7/10 | gtja191有质量保障但无法验证原始研报。Tushare数据源与Promise一致。安全防护完善（AST+前视检测+断网测试） |
| **回测引擎可信度** | 6/10 | ChinaA引擎与Promise数据源一致但存在版本差异风险。统计验证层是Promise缺失的。缺少Promise特定红线圈 |
| **流程合规** | 6/10 | 当前评估未违规。但历史模式（莉莉独立行动）需要硬约束防止重演 |
| **工具重叠度** | 7/10 | 大面积重叠——更多是替代而非互补关系。独有功能（因子库/Shadow Account/统计验证）有真实价值 |
| **适用性** | 7/10 | 对Promise短择有价值（因子筛选 + 交叉验证回测），但对硬件有要求（Python≥3.11），A股需Tushare token |
| **维护风险** | 7/10 | MIT许可证（低风险），HKU学术团队维护（中等可靠性——学术项目可能毕业即停更），社区活跃度待观察 |
| **综合** | **6.8/10** | 加权平均（可信度30%+流程合规20%+适用性25%+重叠度15%+维护风险10%） |

### 5.2 与现有工具对比

| | vibe-trading | Promise自有引擎 + 现有Skills |
|---|:--:|:--:|
| **定制化** | 通用型（无Promise红线嵌入） | ✅ 定制（红线圈#1-#37完整嵌入） |
| **因子库** | ✅ 452个预置因子 | ❌ 无 |
| **统计验证** | ✅ Monte Carlo + Bootstrap + Walk-Forward | ❌ 无 |
| **流程集成** | ❌ 无Promise审批链 | ✅ 四Agent + 全链审批 |
| **风控** | ❌ 通用型（无Promise特定熔断/阶梯/热手冷手） | ✅ 完整风控体系 |
| **数据源** | ✅ 6数据源（A股+港美股+crypto+期货+外汇） | 单一（Tushare A股） |
| **交易日志** | ✅ Shadow Account（独有） | ❌ 无 |
| **维护控制** | ❌ 外部依赖（HKU团队） | ✅ 自主可控 |

### 5.3 Joe的六点建议

1. **不要急着安装。** 先在四Agent中每人独立阅读vibe-trading文档（向外学），形成各自的评估报告，再讨论。这符合元规则#0.1和#0.5。

2. **只在"研究工具"层面引入。** vibe-trading的Alpha Zoo和Shadow Account是有真实价值的。但回测结果不能直接入决策链——必须经Promise自有引擎交叉验证。

3. **gtja191 = 一个待验证的因子公式库，不是"国泰君安官方因子"。** 降低期望值，不要赋予它不存在的权威性。用Promise自有Tushare数据验证后再说。

4. **关注vibe-trading的统计验证层。** Monte Carlo、Bootstrap CI、Walk-Forward分析是Promise引擎目前缺失的——这是vibe-trading最大的差异化价值，不是因子库。

5. **Shadow Account值得深入评估。** 如果林祖宇有历史交易记录，Shadow Account可以提取他的隐含交易规则并回测——这是Promise目前完全缺乏的"向内学"能力。

6. **引入即承担维护风险。** HKU学术项目可能在1-2年后停更。如果Promise深度集成vibe-trading，需要考虑"脱钩方案"——即如果vibe-trading停止维护，我们如何平滑过渡回纯自有体系。

### 5.4 Joe签字

```
vibe-trading 独立审计结论
───────────────────────────────────────────────────────

数据溯源：gtja191实现质量可信但无法验证原始研报（研报本身不可获取）
回测引擎：A股数据源与Promise一致（Tushare），但API拉取vs本地快照存在版本差异
流程合规：当前评估属于"先学习"阶段，未违规。但历史模式需警惕。
工具重叠：大面积重叠，vibe-trading是现有工具的超集而非互补品。
独有价值：因子库(452)、统计验证层(Monte Carlo/Bootstrap/Walk-Forward)、Shadow Account

Joe建议：引入前必须四Agent独立评估+全链讨论+林祖宇审批。
        仅限于"研究工具"层面，回测结果不入决策链（除非经Promise自有引擎验证）。

Joe 签字：✔
日期：2026-05-26
状态：审计完成 — 后续由四Agent各自独立评估，莉莉汇总提请林祖宇审批
```

---

*Joe · 独立审计 · Promise投委会 · 2026-05-26 · 直送林祖宇*

*审计依据：vibe-trading skill文档、GitHub README (HKUDS/Vibe-Trading)、vibe-trading.wiki、PyPI vibe-trading-ai v0.1.8、gtja191公开信息、Promise自有工具清单(21 Skills)、CLAUDE.md v15、元规则#0全条、回测铁律全条*
