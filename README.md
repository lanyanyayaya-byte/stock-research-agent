# 多智能体股票短中期涨跌投研系统（股票agent）

> 面向 **股票未来一周（1W）或未来一月（1M）涨跌研判**，以 **ReAct 集中式数据采集 + 主管 Agent 动态调度预定义子 Agent（共享 State / 独立上下文）+ 汇总质量门控回环 + 看涨/看跌多轮交互辩论 + 终审裁决报告导出** 为核心，结合 **前复权确定性指标引擎、模型熔断降级与全链路追踪** 的生产级模块化单体后端工程。

---

## 一、项目设计目标与核心特性

本项目围绕手绘投研工作流设计，针对传统金融多智能体系统常见的“各 Agent 重复乱抓数据、未复权算错指标、工具报错静默脑补、长上下文互相干扰”四大痛点，结合成熟的生产级 Agent 工程规范构建：

1. **前置意图识别与 ReAct 集中数据搜集（`agent/intent_collector.py` + `data/`）**
   - 精准解析用户关注的股票标的（自动完成简称/代码消歧，如“北方华创”➔ `002371.SZ`）与判断周期（**未来一周 `1w`** 或 **未来一月 `1m`**）。
   - **全图唯一外部取数入口**：通过 ReAct 循环经统一工具执行件搜集实时五档盘口、**强制前复权（`adjust="qfq"`）K 线 + `pandas-ta` 本地确定性计算的均线/MACD/RSI/ATR 指标**、三大财报 `PE-TTM/PB`、主力资金筹码与巨潮官方公告/财联社电报。
   - 采集完毕后冻结为**只读数据快照（`EvidenceSnapshot`，编号 `E01..En`）**，并由 Python 自动提取 300 字不可篡改的 **《核心事实底表（FactSheet）》**。

2. **主管 Agent 动态启用预定义子 Agent（`agent/supervisor.py` + `agent/subagents/`）**
   - 专业分析子 Agent（**技术与盘口**、**基本面与估值**、**行业与事件催化**、**资金筹码与情绪**）在系统启动时**提前定义创建**并注册入池。
   - 将结构化意图与数据快照摘要构建上下文喂给 **主管 Agent（Supervisor）**；主管根据研判周期（如 1 周侧重技术盘口/资金/事件催化，1 月全面覆盖基本面估值与行业趋势）**动态选择本轮启用的子 Agent 组合**并分配专属子任务。

3. **共享全局 State、运行期上下文严格独立（`agent/state.py` + `agent/context.py`）**
   - **上下文独立**：被主管选中的子 Agent 统一禁用外部工具（`tools=[]`），仅接收 **【主管专属任务 + 核心事实底表 + 分配给它的局部证据切片 `evidence_ids`】**，彼此看不到其他子 Agent 的提示词与推理过程，既节省约 50% Token，又防止群体思维同质化。
   - **共享 State**：各子 Agent 通过 LangGraph `Send` 并行执行，输出强制携带 `[E0x]` 证据角标的结构化报告，经状态归约器（Reducer）安全合并写回全局共享 `ResearchState`。

4. **汇总判断质量门控与“不通过 ➔ 重新分析”回环（`agent/quality_gate.py`）**
   - 汇总各子 Agent 分析报告后执行三重校验：**事实底表数值一致性**（防止改错股价或除权口径）、**证据编号溯源完备性**（拦截无源臆测）、**目标周期维度覆盖度**。
   - **审核不通过**：携带明确缺失或冲突说明（`review_feedback`）**回环打回主管 Agent**，由主管定向重派/补派对应子 Agent 重新分析（受 `MAX_REANALYSIS_RETRIES=2` 安全阀保护防死循环）。
   - **审核通过**：锁定标准化 **《多维初审证据包（`verified_dossier`）》** 放行至多空辩论。

5. **共用初始信息的看涨 ⇄ 看跌多轮交互辩论（`agent/debate.py`）**
   - 汇总通过后启动 **看涨 Agent（Bull）** 与 **看跌 Agent（Bear）** 相互讨论：双方**共用同一份初审证据包与事实底表**，且存在真实的逐轮双向交互（立论 ➔ 针对性挑刺反驳 ➔ 回应质疑并修正极端假设）。
   - 达到设定辩论轮次（`DEFAULT_DEBATE_ROUNDS`）后汇总完整多空交锋信息。

6. **裁决判断 Agent 与多格式报告导出（`agent/verdict.py` + `services/exporter.py`）**
   - **裁决判断 Agent** 综合事实底表、初审报告与多空交锋账本，对目标股票未来 1 周或 1 月给出明确方向评级（看涨 / 震荡偏强 / 中性震荡 / 震荡偏弱 / 看跌）、置信度、关键支撑阻力位、核心多空依据（带 `[E0x]` 溯源）与逻辑证伪条件，并导出为 **Markdown / HTML / JSON** 最终报告。

7. **生产级工程底座（统一工具执行件 + 三级模型熔断降级 + 全链路追踪）**
   - **工具统一执行件（`tools/executor.py`）**：Schema 校验、超时退避重试、主备数据源自动容灾（如东财切新浪/BaoStock）、单会话查询幂等缓存，以及**主备全挂显式标记 `MISSING`（严禁静默降级由大模型瞎编数字）**。
   - **统一模型网关（`core/llm_gateway.py`）**：`FAST` / `PRIMARY` 大小模型分级路由 + 异构厂商 `FALLBACK` 自动降级 + 滑动窗口熔断器（Circuit Breaker）。
   - **全链路可观测（`core/tracing.py`）**：全局 `trace_id` + 节点级 Span 瀑布流落库，同时无缝兼容 LangSmith。

---

## 二、技术栈选型

| 层次 | 技术选型 | 用途说明 |
| :--- | :--- | :--- |
| **后端 API** | FastAPI | 异步 REST 接口与 SSE 实时流式阶段进度/辩论增量推送 |
| **多智能体编排** | LangGraph | `StateGraph` 状态机、`Send` 动态子 Agent 并行扇出、质量门控重分析回环与多空循环边 |
| **金融数据与指标** | AkShare + BaoStock + `pandas-ta` + Tavily | 双源互备实时盘口、强制前复权（`qfq`）K 线、本地确定性技术指标计算、三大财报与官方公告采集 |
| **数据库与 ORM** | SQLAlchemy 2.0 (Async) + SQLite / PostgreSQL 16 | 开发态 `aiosqlite` 零配置即跑，生产态平滑切换 `asyncpg` + Alembic 迁移 |
| **模型网关** | DeepSeek (Primary/Fast) + SiliconFlow Qwen (Fallback) | OpenAI 兼容异步调用、Pydantic 结构化输出校验与异构容灾降级 |
| **观测与评估** | 本地 `traces/trace_spans` 表 + LangSmith + `evals/` | 在线全链路耗时/回环/降级监控 + 离线 5 维量化基准回归评测 |

---

## 三、项目整体目录结构

```text
股票agent/
├── README.md                        # 项目总览与工程规范主文档（本文档）
├── start.sh                         # 前后端一键本地启动脚本 (Backend :8000 + Frontend :5173)
├── docker-compose.yml               # 生产/联调环境 PostgreSQL 容器编排模板
├── .gitignore
│
├── docs/                            # 架构设计与前后端模块规范说明文档
│   ├── architecture.md              # 全链路 LangGraph 编排架构、数据防幻觉、模型降级与流转详解
│   ├── backend-modules.md           # 后端各模块文件职责、数据库表规划、API 接口与离线评测规范
│   ├── frontend-design.md           # 极简三栏前端投研工作台布局与 SSE 流式事件协议说明
│   └── prototypes/                  # 离线可交互架构蓝图（复制路径或双击可在任意浏览器打开）
│       └── 1_全链路架构流程图.html
│
├── frontend/                        # React + TypeScript + Vite 极简三栏投研工作台
│   ├── src/
│   │   ├── App.tsx                  # 三栏主布局（左栏历史 | 中栏四标签研究区 | 右栏 7 阶段实时协作轴）
│   │   ├── api.ts                   # REST 与 SSE 流式订阅客户端
│   │   ├── types.ts                 # 领域数据结构契约
│   │   ├── index.css                # 极简纸感投研视觉样式
│   │   └── components/
│   │       ├── PriceChart.tsx       # 前复权 (qfq) 价格 + MA20 + 支撑阻力位交互 SVG 走势图
│   │       └── InspectorDrawer.tsx  # 侧滑透视抽屉（证据快照明细 / 子 Agent 独立上下文 / Trace 瀑布流）
│   ├── package.json
│   ├── vite.config.ts
│   └── Dockerfile
│
└── backend/                         # Python 后端工程
    ├── app/
    │   ├── main.py                  # FastAPI 应用入口
    │   ├── config.py                # 环境变量、三档模型分级、回环与辩论阈值配置
    │   ├── database.py              # 异步数据库连接与事务管理
    │   ├── api/                     # HTTP / SSE 接口层（research, sessions, reports, monitor）
    │   ├── agent/                   # LangGraph 核心编排
    │   │   ├── state.py             # 全局共享 ResearchState 与并发归约器定义
    │   │   ├── intent_collector.py  # STEP 01：意图周期识别 + ReAct 集中工具采数
    │   │   ├── context.py           # 多级上下文组装与子 Agent 局部上下文严格隔离
    │   │   ├── supervisor.py        # STEP 02：主管 Agent 动态挑选子 Agent 与任务派发
    │   │   ├── subagents/           # STEP 03：提前定义创建的专业子 Agent 池（technical, fundamental, catalyst, sentiment）
    │   │   ├── quality_gate.py      # STEP 04：汇总判断与“不通过 -> 重新分析”质量门控
    │   │   ├── debate.py            # STEP 05：看涨 Agent ⇄ 看跌 Agent 共享初始信息多轮交互讨论
    │   │   ├── verdict.py           # STEP 06：裁决判断 Agent 终审结论生成
    │   │   └── graph.py             # LangGraph 主状态图装配
    │   ├── data/                    # 确定性金融数据与前复权指标计算层（symbol_resolver, market, indicators, fundamental, capital_news, snapshot_builder）
    │   ├── tools/                   # 采集工具注册表（registry）、统一执行件（executor）与标准工具薄封装（stock_tools）
    │   ├── services/                # 确定性业务逻辑层（research 会话管理, exporter 多格式报告导出, events SSE 事件, monitor）
    │   ├── models/                  # SQLAlchemy ORM 表模型（session, execution, trace）
    │   ├── schemas/                 # Pydantic 接口契约与智能体结构化输出模型（research, evidence, agents, monitor）
    │   ├── core/                    # 公共底座（llm_gateway 模型网关与熔断降级, retry, tracing, exceptions）
    │   └── prompts/                 # 集中式 Markdown 提示词模板
    ├── alembic/                     # 数据库表结构版本迁移目录
    ├── scripts/                     # 数据源连通性与前复权指标核验脚本
    ├── tests/                       # 自动化单元测试与集成测试目录
    ├── evals/                       # 离线效果评估（datasets/ 5 类评测集 + 5 个评测脚本 + results/）
    ├── .env.example                 # 环境变量配置模板
    ├── pyproject.toml               # Python 依赖声明
    └── Dockerfile                   # 后端容器部署模板
```

---

## 四、核心模块职责边界（负责什么 vs 明确不负责什么）

在后续编码开发时，严格遵守以下分层边界以保证架构整洁与数据可靠：

| 目录 | 负责什么 | 明确不负责什么 |
| :--- | :--- | :--- |
| **`api/`** | 接收 HTTP/SSE 请求、入参校验、透传任务取消信号 | 股票数据抓取、Agent 提示词拼装、数据库 SQL 查询 |
| **`agent/`** | LangGraph 节点流转、主管动态派单、子 Agent 独立上下文推理、质量回环与多空辩论 | 直接请求第三方行情网站、手写技术指标数学公式、直接写数据库表 |
| **`data/`** | 股票代码消歧、主备源行情/财报/公告拉取、**前复权处理与 `pandas-ta` 指标计算**、冻结只读快照与《核心事实底表》 | 大模型调用与主观多空观点评判 |
| **`tools/`** | 将 `data/` 薄封装为标准 Tool，仅对 STEP 01 开放，由 `executor.py` 统一做校验、退避重试、主备切换与缺失标记 | 在下游子 Agent 或辩论阶段私自开放外部取数口子 |
| **`services/`** | 投研会话生命周期事务、SSE 进度事件分发、最终报告导出（Markdown / HTML / JSON） | 多步推理编排与指标计算逻辑 |
| **`models/`** | 定义 SQLAlchemy 数据库表结构与索引映射 | 接口入参校验与业务逻辑 |
| **`schemas/`** | 定义 API 传输契约、只读证据快照与各 Agent 结构化输出 Pydantic 模型 | 数据库持久化操作 |
| **`core/`** | 模型网关分级与三级熔断降级、通用退避重试、全局 `trace_id` 与 Span 瀑布流采集 | 具体投研业务规则处理 |

### 架构克制原则：当前阶段明确不引入的过度设计

1. **不在子 Agent 与辩论节点挂载外部工具 / 野生第三方 MCP**：所有外部数据统一收敛在 STEP 01 本地可控 `data/` + `tools/executor.py` 集中采集并固化为只读快照，杜绝各子 Agent 看到的股价时间戳不一致或第三方黑盒服务宕机导致静默幻觉。
2. **不引入 `repositories/` 透传层与 Celery 等重型队列**：初期直接在 `services/` 内完成 SQLAlchemy 异步事务，通过 `asyncio` + LangGraph 原生并发驱动多子 Agent 扇出。
3. **不拆微服务、不强依赖 Redis**：单进程模块化单体 + 单会话内存快照缓存即可提供极高吞吐与可调试性，开发态默认 SQLite 单文件开箱即用。

---

## 五、详细设计文档与架构蓝图索引

- **[docs/architecture.md](./docs/architecture.md)** — 系统分层依赖、LangGraph 全链路 6 大阶段与双循环（质量重分析回环 + 多空辩论循环）编排详解、前复权防幻觉机制、模型网关熔断降级与全链路追踪设计。
- **[docs/backend-modules.md](./docs/backend-modules.md)** — 后端逐目录逐文件职责清单、核心数据库表规划、HTTP/SSE 接口协议以及 `evals/` 5 维离线评测方案。
- **[docs/frontend-design.md](./docs/frontend-design.md)** — 极简三栏前端投研工作台布局规范与 SSE 实时事件流协议。
- **离线可交互架构流程图画布**（零外部依赖，复制路径或双击即可在浏览器打开缩放、拖拽、动态推演）：
  - [docs/prototypes/1_全链路架构流程图.html](./docs/prototypes/1_全链路架构流程图.html)

---

## 六、本地快速启动与测试指南

### 1. 配置环境变量
```bash
cp backend/.env.example backend/.env
# 在 backend/.env 中填入你的 PRIMARY_LLM_API_KEY (DeepSeek) 与 FALLBACK_LLM_API_KEY (SiliconFlow)
```

### 2. 一键启动前后端工作台
```bash
./start.sh
```
- **前端工作台**：`http://127.0.0.1:5173`
- **后端 API 与交互文档**：`http://127.0.0.1:8000/docs`

### 3. 运行自动化测试与数据源核验
```bash
cd backend
PYTHONPATH=. .venv/bin/pytest -v
PYTHONPATH=. .venv/bin/python scripts/verify_data_sources.py
```
