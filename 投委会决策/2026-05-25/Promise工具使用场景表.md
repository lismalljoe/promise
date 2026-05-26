# Promise 工具使用场景表

**2026-05-26 | 基于R1-R9调研+生态搜索 | 持续更新**

---

## 一、数据层

| 工具 | 类型 | 成本 | 覆盖 | Promise 使用场景 | 状态 |
|------|------|:--:|------|------|:--:|
| **Tushare Pro** | API | ¥200/年 | A股全市场2010-2026 | **主力数据源**：日线+龙虎榜+融资融券+北向 | ✅ 已接入 |
| **Baostock** | API | 免费 | A股2006+ | 备选数据源（网络不稳） | ⚠️ 备用 |
| **AData** | 爬虫 | 免费 | 分钟线+两融 | 备选分钟线（稳定性待验证） | ⚠️ 备用 |
| **AKShare** | 爬虫 | 免费 | 多市场 | 本机网络阻断，不可用 | ❌ |
| **cn-financial-mcp** | MCP | 免费 | A股42工具 | **免费替代wudao-mcp**：行情/财报/板块/宏观 | ⏳ 待安装 |
| **china-stock-mcp** | MCP | 免费 | A/B/H股30+指标 | 技术指标计算+筹码分布+研报 | ⏳ 待评估 |
| **wudao-mcp** | MCP | 待确认 | A股K线/龙虎榜/板块/涨停 | 域名被墙，待用户确认价格 | ⏳ 待确认 |

## 二、因子与研究层

| 工具 | 类型 | Promise 使用场景 | 状态 |
|------|------|------|:--:|
| **FinanceMCP-Alpha** | MCP | WorldQuant 101 Alpha因子计算→增强R3因子评分 | ⏳ 待安装 |
| **longbridge-candlestick** | Skill | 15种K线形态识别→增强R4 PA信号 | ✅ 已安装 |
| **Vibe-Trading** | Skill | 因子库+回测引擎+benchmark对照 | ✅ 已安装 |
| **gtja191因子** | 开源参考 | 10因子→三模式嵌入（R3产出） | ✅ 已集成 |
| **Qlib + RD-Agent** | 开源 | AI因子挖掘（微软研究院） | ⏳ 远期储备 |

## 三、回测与引擎层

| 工具 | 类型 | Promise 使用场景 | 状态 |
|------|------|------|:--:|
| **手写回测脚本** | 自研 | 当前主力：pull_tushare_v2.py+回测引擎系列 | ✅ 在用 |
| **LEAN (QuantConnect)** | 开源引擎 | Docker本地回测，需付费订阅才能用CLI | ❌ 付费墙 |
| **VectorBT** | Skill | 高性能向量化回测（已安装） | ⏳ 待评估替代手写引擎 |
| **autostrategy** | Skill | AI驱动策略生成+五维度评分+自主优化 | ⏳ 待评估 |
| **stock_strategy_lab** | 开源 | 三层多智能体架构参考 | ⏳ 架构参考 |

## 四、Agent与流程层

| 工具 | 类型 | Promise 使用场景 | 状态 |
|------|------|------|:--:|
| **Promise 四Agent体系** | 自研 | 锦言/盈丰/韵衡/Joe + 莉莉裁决 | ✅ 在用 |
| **superpowers:*** | Skill | brainstorming/dispatching/verification | ✅ 已安装 |
| **hookify** | Skill | 流程规则固化 | ✅ 已安装 |
| **loop (CronCreate)** | Skill | L1交易日15:30 / L2周日20:00 | ✅ 已配置 |
| **A-Scope-Research** | 开源 | 5智能体协作辩论→参考其辩论机制 | ⏳ 架构参考 |
| **TradingAgents-Astock** | 开源 | 65K Star多Agent框架A股适配 | ⏳ 架构参考 |

## 五、文档与输出层

| 工具 | 类型 | Promise 使用场景 | 状态 |
|------|------|------|:--:|
| **document-skills:*** | Skill | PDF/Excel/Word/PPT 读写 | ✅ 已安装 |
| **data-analysis** | Skill | Excel/CSV数据分析 | ✅ 已安装 |
| **humanize-chinese** | Skill | 中文投研去AI味 | ✅ 已安装 |

---

## 六、优先级行动清单

| 优先级 | 行动 | 预期收益 |
|:--:|------|------|
| **P0-立即** | 装 **cn-financial-mcp** | 免费A股MCP数据，42工具替代wudao-mcp |
| **P1-本周** | 装 **FinanceMCP-Alpha** | 101 Alpha因子直接增强R3 |
| **P1-本周** | 评估 **VectorBT** 替代手写回测 | 减少引擎开发工作量 |
| **P2-本月** | 参考 **stock_strategy_lab** 架构 | 优化Promise四Agent体系 |
| **P3-远期** | 评估 **Qlib + RD-Agent** | AI因子挖掘 |
