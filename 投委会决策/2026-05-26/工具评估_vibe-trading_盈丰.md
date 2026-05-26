# 工具评估：vibe-trading MCP 操作可行性

**盈丰 · 基金经理 | 2026-05-26**
**评估项**：vibe-trading MCP接入 — 能否替代/增强现有引擎？

---

## 前置：现有引擎资产盘点

在评估新工具前，先明确我们**已经有什么**：

```
脚本工具/engine/          ← Track 1 尾盘摸彩引擎（6模块，近完成）
├── data_loader.py        → parquet加载+MA/ATR/HV/量比等12项指标批量计算
├── gates.py              → 二元门禁（市场闸门+Tier1资格+Tier2信号）
├── factors.py            → 5因子评分（动量/量比/趋势/区间/PA）
├── signal_generator.py   → 主编排器（加载→门禁→评分→定仓→风控→输出JSON）
├── position_sizer.py     → 以损定仓+Slot检查
└── __init__.py

短择引擎/                 ← 风控+主引擎
├── risk_control.py       → 韵衡6项硬编码风控底线（148行）
├── tail_scalp_engine.py  → 主引擎入口
├── risk_control_test.py  → 风控单元测试
└── simulate_risk_control.py → 风控模拟

脚本工具/
├── phase0_verify.py      → Track 2 一键验证（V1-V4已实现，315行）
├── 回测引擎_v4.3.py       → 完整回测引擎（历史积累）
└── config.json           → 引擎配置
```

**关键事实**：Track 1 尾盘摸彩引擎**已近完成**。DataLoader→Gates→Scorer→Sizer→RiskControl完整链路已编码。剩余工作：集成测试+1周模拟。

---

## 一、vibe-trading 是什么

| 维度 | 详情 |
|------|------|
| 来源 | HKUDS（香港大学），开源 |
| PyPI | `vibe-trading-ai` v0.1.8 |
| Python | 要求 3.11+ |
| 安装 | `pip install -U vibe-trading-ai` |
| MCP | `vibe-trading-mcp`（stdio transport）|
| 性质 | AI驱动的多Agent量化工作空间——不是单纯的因子库，是带LLM Agent的完整系统 |

### 核心能力清单

| 模块 | 内容 | 与我们引擎的相关性 |
|------|------|:--:|
| Alpha Zoo | 452因子（qlib158 + alpha101 + gtja191 + academic） | **高** — 可对标我们5因子 |
| 7回测引擎 | Monte Carlo, Bootstrap CI, Walk-Forward等 | **中** — 可做独立交叉验证 |
| 22 MCP工具 | 因子分析/回测/优化等 | **中** — 但我们的SOP不支持22个工具同时用 |
| Quant Toolkit | IC/IR分析, Black-Scholes, MVO/Risk Parity/BL | **低** — Promise不用衍生品/MVO |
| 29 Agent Swarm | 预建多Agent投资流程 | **低** — 与Promise四Agent体系冲突 |
| 68+ skills | 8大类金融技能 | **低** — 大部分与Promise无关（加密/期货/美股） |

---

## 二、接入成本评估

### 2.1 安装：5分钟？—理论上可以，实际上大概率不行

```
pip install vibe-trading-ai    # 1分钟
vibe-trading init              # 交互式配置，3-5分钟
vibe-trading-mcp               # 启动MCP server
```

**已知的坑**：

1. **Windows兼容性**。vibe-trading的TUI基于Textual/rich，Windows终端支持不完整。`vibe-trading` TUI在cmd/powershell下大概率乱码或崩溃。`vibe-trading-mcp`（stdio）理论上可在Windows下运行——但stdio transport在Windows上的换行符处理历史上bug很多。

2. **依赖冲突**。vibe-trading-ai依赖pandas/numpy/scipy等。我们的引擎也已安装这些包。如果版本不兼容（如它要求pandas≥2.0而我们惯性装了1.x），pip install可能降级我们的pandas→引擎脚本可能崩溃。这是**最危险的坑**——装完vibe-trading后发现phase0_verify.py跑不动了。

3. **Python 3.11+要求**。我们当前Python版本？需确认。如果我们是3.10或更低，需要先升级Python。

4. **MCP配置复杂度**。vibe-trading-mcp作为MCP server需要配置到Claude Code的mcp.json中。路径、环境变量、工作目录都需要正确设置。而且vibe-trading本身也是MCP client（可加载其他MCP server的工具），这个嵌套关系可能产生工具名冲突。

5. **E盘数据路径**。vibe-trading默认不会知道我们的数据在`D:/PromiseDB/tushare/daily/`。需要配置数据路径映射。如果它要求用它的数据格式（而非parquet），还需要数据转换。

**实际接入成本预估**：不是5分钟，是1-3小时（含调试）。如果遇到依赖冲突或Windows TUI问题，可能需要半天。

### 2.2 接入后的使用成本

vibe-trading 22个MCP工具如果全部加载到Claude Code，会产生两个问题：
- **工具污染**：莉莉（Claude主线程）面对30+个工具（现有+22个新增），决策效率下降
- **认知负荷**：68个skills+29个Agent团队，理解全部功能需要大量时间——而这时间的ROI很低，因为大部分与A股ETF短择无关

---

## 三、与现有引擎的关系：互补还是替代？

### 3.1 逐模块对照

| 我们的引擎模块 | vibe-trading对应能力 | 替代？ | 理由 |
|:--------------|:-------------------|:------:|------|
| `data_loader.py` | 无（vibe-trading用自己的数据源） | **否** | 我们绑定D:/PromiseDB parquet格式，vibe-trading不会读我们的数据 |
| `gates.py` | 无（二元门禁是Promise特有设计） | **否** | vibe-trading是通用量化工具，没有象限系统/市场闸门/Tier1资格门禁 |
| `factors.py` | Alpha Zoo 452因子 IC分析 | **互补** | vibe-trading可验证我们的5因子是否选对了，但不替代评分逻辑 |
| `signal_generator.py` | 无（是我们策略的编排逻辑） | **否** | 主编排器是Promise特有流程，任何外部工具无法替代 |
| `position_sizer.py` | 无（以损定仓是方方土方法论） | **否** | vibe-trading的仓位管理是MVO/Risk Parity——不适配20,000元小资金 |
| `risk_control.py` | 无（韵衡6项硬编码规则） | **否** | 韵衡风控底线是Promise治理体系的一部分，不是通用风控可以替代 |
| `phase0_verify.py` | 7回测引擎可做交叉验证 | **互补** | 我们的V1-V4是针对性验证；vibe-trading的回测可做独立第二意见 |
| 赚钱力评分 | 无 | **否** | Promise特有评分体系 |

### 3.2 结论：互补，不可替代

vibe-trading能做的事：通用因子研究、回测方法交叉验证、IC分析。  
vibe-trading不能做的事：执行Promise特定的短择策略、理解象限系统、遵守韵衡风控底线、以损定仓、热手/冷手机制。

**核心原因**：Promise策略是**治理体系+规则+流程**的产物，不是纯数学模型。vibe-trading是通用量化工具包——它能计算因子IC，但不能理解"震荡偏强象限下尾盘摸彩最多2笔"这样的治理规则。

### 3.3 引擎还要不要维护？

**要。** 理由：
1. `tail_scalp_engine.py` v1.5+`脚本工具/engine/`是Promise策略的**可执行形式**——没有它们就没有策略执行
2. phase0_verify.py是D级数据验证的**唯一实现**——vibe-trading不会运行这个脚本
3. 我们的引擎绑定Promise的数据路径、SOP流程、韵衡风控底线——全链路定制

vibe-trading是**研究辅助工具**，不是引擎替代品。

---

## 四、对Track 1-3路线图的影响

### 4.1 可以砍掉的

| 项目 | 原来怎么做 | 接入vibe-trading后 | 砍？ |
|------|---------|-------------------|:--:|
| 因子IC手算 | 锦言手工从研报提取IC值 | vibe-trading Alpha Zoo一键跑gtja191 IC分析 | **可砍** — 节省锦言每月2-3小时 |
| 回测结果独立验证 | 仅Promise自测，无交叉验证 | 用vibe-trading的7引擎跑一遍对照 | **可砍** — 增加回测可信度 |
| 海龟参数调优 | 手工写phase0_verify V1 | vibe-trading的Walk-Forward优化可做对照 | **不可砍** — phase0_verify.py已实现，且更精确控制了我们的策略定义 |

### 4.2 必须保留的

| 项目 | 为什么不能交给vibe-trading |
|------|--------------------------|
| **phase0_verify.py** | 已实现。V1/V2/V3/V4全部基于Promise的ETF池+parquet数据+市场分段。vibe-trading不知道我们的标的池、不读我们的数据格式、不按我们的市场状态分段。**如果让vibe-trading重新实现一遍验证，需要重新配置数据源、重写策略定义——比用现有脚本更慢。** |
| **Track 1 尾盘摸彩引擎** | 已完成6模块编码。vibe-trading无法替代二元门禁+Tier1/Tier2+5因子评分+以损定仓+韵衡风控的完整链路。 |
| **韵衡风控底线** | 6项硬编码规则嵌入的是Promise治理逻辑，不是通用风控公式。 |
| **一键脚本 run_all_signals.py** | 必须基于我们的引擎，运行我们的数据，输出我们的JSON格式。vibe-trading不会做这事。 |
| **1周模拟运行** | 验证的是林祖宇的SOP执行流畅度，不是策略本身。vibe-trading不涉及。 |
| **Track 3 波段趋势+熊市超跌** | 无论形态A或B，都必须基于Promise自制代码——需要嵌入象限路由、死亡区检测、二元门禁。vibe-trading只能做参考验证。 |

### 4.3 时间线影响

```
当前时间线（R3裁决）:
  Week 1: Track 1编码 + Track 2 Phase 0验证
  Week 2: Track 3集成 + 单年验证
  Week 3-4: 全量回测 + 压力测试

接入vibe-trading后的修正时间线:
  Week 1: Track 1编码 + Track 2 Phase 0（不变）
    + vibe-trading评估性接入（装好，跑通基础功能） [新增: 2-3h]
  Week 2: Track 3集成 + 单年验证（不变）
    + vibe-trading因子IC对标（gtja191 × 我们的5因子） [新增: 1-2h]
  Week 3-4: 全量回测（不变）
    + vibe-trading回测交叉验证（选1-2个引擎跑对照） [新增: 2-3h]

总计新增: 约5-8小时。不阻塞任何现有Track。
```

---

## 五、独立判断：可操作还是先等等？

### 5.1 天平两端

| 接入的理由 | 不接入的理由 |
|-----------|------------|
| gtja191因子IC对标——验证我们5因子是否选了最优 | 我们的5因子已选好，引擎已编码。换因子=引擎重写 |
| 7回测引擎交叉验证——增加回测可信度 | phase0_verify.py已实现4项验证，不需要额外引擎 |
| 452因子的知识价值——了解业界标准 | 锦言R3已研究gtja191，产出10候选因子 |
| HKUDS学术背景——方法论有保障 | v0.1.8 = 早期版本，bug多，API不稳定 |
| 免费开源 | 维护成本（版本升级/API变化/依赖冲突）自己承担 |
| MCP协议——与Claude Code集成方便 | 22个工具涌入=莉莉决策负担增加。Windows兼容性未验证 |

### 5.2 盈丰的判断

**有条件接入。不是现在。**

理由：
1. **时机不对**。Track 1引擎编码最后冲刺阶段（剩余集成测试+模拟运行），Track 2 Phase 0验证刚开始跑。此时引入新工具=分心=拖延交付。工具永远可以后装，引擎必须先跑起来。

2. **接入成本被低估**。"5分钟pip install"是乐观估计。Windows兼容性调试+依赖冲突解决+数据路径配置，实际需要1-3小时。这1-3小时本可以用于跑完phase0_verify.py的4项验证。

3. **真正的价值在Track 3之后**。vibe-trading的两大核心价值（因子IC对标+回测交叉验证）都是**验证已有结果**的工作——不需要在引擎编码阶段做。等全量回测结果出来后，用vibe-trading做独立验证，这才是正确的顺序。

4. **但不要让好奇心变沉没成本**。林祖宇的20,000元在等待建仓。每多一天的延迟都是机会成本。先交付引擎→先跑验证→先实盘。工具优化是锦上添花。

### 5.3 建议的接入节奏

```
Phase A（现在，5分钟）: NOT install.
  → 浏览器打开 https://github.com/HKUDS/Vibe-Trading README
  → 确认22个MCP工具名称和功能描述
  → 标记3-5个与Promise直接相关的工具（因子IC/回测/Alpha Zoo）
  → 输出: "待后续接入工具清单.md"（放到投委会决策目录）

Phase B（Track 3完成后，约1-2周后）:
  → 在新虚拟环境中 pip install vibe-trading-ai（隔离依赖）
  → 跑通 vibe-trading-mcp
  → 用Alpha Zoo验证我们5因子vs gtja191——IC对比
  → 选1-2个回测引擎跑对照
  → 如果验证结果支持现有方向 → 继续
  → 如果验证结果暴露重大问题 → 回调参数

Phase C（全量回测完成后，约3-4周后）:
  → 如果vibe-trading的因子IC对标和回测交叉验证持续提供价值
  → 考虑在SOP中加入一个可选的"vibe-trading交叉验证"步骤
  → 仅作为月度的研究辅助，不进入每日SOP
```

---

## 六、一句话总结

> **vibe-trading是好的研究工具，但不是现在。先让我们的引擎跑起来、phase0_verify出结果、Track 3落地——再用vibe-trading做独立验证。工具后装永远来得及，钱先赚起来。**
>
> 如果非要现在做一件事：浏览器打开README，标记有用的5个工具，建一个"待评估清单"。5分钟。

---

## 附录：待后续评估的5个vibe-trading工具

从22个MCP工具中，以下5个与Promise直接相关：

| # | 工具名（推测） | 用途 | 对Promise的价值 | 评估优先级 |
|:-:|------|------|------|:--:|
| 1 | `analyze_factor_ic` | 因子IC/IR分析 | 验证我们5因子的IC是否在gtja191中排前列 | P0 |
| 2 | `run_backtest` | 单策略回测 | 对我们的回测结果做独立交叉验证 | P0 |
| 3 | `alpha_zoo_search` | 452因子搜索 | 如果我们5因子IC不理想，寻找替代因子 | P1 |
| 4 | `monte_carlo_sim` | 蒙特卡洛模拟 | 验证我们的回测尾部风险估计是否充分 | P1 |
| 5 | `walk_forward_optimization` | 前向优化 | 验证参数稳定性（是否有过拟合） | P2 |

---

*盈丰 · 基金经理 · Promise投委会 · 2026-05-26*

*评估依据：脚本工具/engine/全部6模块代码审查 + 短择引擎/risk_control.py审查 + phase0_verify.py审查 + vibe-trading PyPI/GitHub公开信息 + R3莉莉终裁Track 1-3时间线 + 林祖宇Windows运行环境实际限制。*

*核心立场：可执行性优先于工具完备性。一个能跑的引擎+手动分析 > 一个完美的工具链但引擎没跑起来。*
