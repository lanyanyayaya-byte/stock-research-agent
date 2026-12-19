# 后端模块清单、数据模型、接口规范与评估体系说明

本文档详细定义 `backend/` 各子目录的文件职责边界、数据库表结构设计、金融数据标准化铁律、HTTP/SSE 接口契约以及 `evals/` 离线评测方案。

---

## 一、后端目录与逐文件职责速查

### 1. 应用入口、配置与数据库（`app/` 根级）
- `main.py`：FastAPI 实例初始化、CORS 配置、数据库连接池生命周期管理、路由挂载与全局领域异常捕获。
- `config.py`：基于 `pydantic-settings` 统一管理三档模型（`PRIMARY` / `FAST` / `FALLBACK`）、最大重分析回环次数 `MAX_REANALYSIS_RETRIES`、默认多空辩论轮次 `DEFAULT_DEBATE_ROUNDS`、超时与熔断阈值。
- `database.py`：SQLAlchemy 2.0 `AsyncEngine` 与 `async_sessionmaker` 封装，无缝支持开发态 SQLite 与生产态 PostgreSQL。

### 2. HTTP / SSE 接口层（`app/api/`）
- `research.py`：提交股票涨跌研判任务、建立 SSE 流式通道推送 7 阶段实时进展与多空辩论发言、协作式取消运行中任务。
- `sessions.py`：历史投研会话列表查询、单次任务的只读 `EvidenceSnapshot` 与《核心事实底表》查询、各子 Agent 独立输入上下文与输出透视检视。
- `reports.py`：获取最终裁决结构化结论，触发并下载 Markdown / HTML / JSON 报告文件。
- `monitor.py`：查询 `ModelGateway` 实时熔断/降级状态、数据源成功率统计及单次任务 `Trace / Span` 瀑布流明细。

### 3. LangGraph 多智能体编排层（`app/agent/`）
- `state.py`：全局共享 `ResearchState` 定义，含并发子 Agent 写回 `analyst_reports` 的安全合并归约器（Reducer）。
- `intent_collector.py`：**STEP 01** 节点，完成股票标的消歧、1周/1月周期识别，并通过 ReAct 循环集中调用 `tools/` 生成只读证据快照与《核心事实底表》。
- `context.py`：**多级上下文组装器**，负责主管调度上下文组装、**子 Agent 独立局部上下文切片隔离**，以及多空辩论共享初审包组装。
- `supervisor.py`：**STEP 02** 主管 Agent 节点，根据周期与任务（或审核打回意见）从预注册池动态选择子 Agent 并通过 `Send` 并发派单。
- `subagents/registry.py`：提前定义并实例化的专业子 Agent 注册池（统一关闭 `tools=[]`）。
- `subagents/technical.py`：预定义子 Agent — **技术与盘口分析 Agent**（前复权趋势、技术指标、五档盘口与 ATR 波动位）。
- `subagents/fundamental.py`：预定义子 Agent — **基本面与估值分析 Agent**（三大财报增速、盈利现金流质量、PE-TTM/PB 估值）。
- `subagents/catalyst.py`：预定义子 Agent — **行业与事件催化 Agent**（巨潮官方公告、研报预期、财联社快讯与周期事件窗口）。
- `subagents/sentiment.py`：预定义子 Agent — **资金筹码与情绪分析 Agent**（主力资金流、两融余额、股东户数集中度与情绪极值）。
- `quality_gate.py`：**STEP 04** 汇总判断节点，核验事实底表一致性与 `[E0x]` 证据绑定，决定“不通过打回主管重新分析”或“通过进入多空辩论”。
- `debate.py`：**STEP 05** 看涨 Agent ⇄ 看跌 Agent 双向交互讨论节点组，共用初审信息包按轮次立论与反驳。
- `verdict.py`：**STEP 06** 裁决判断 Agent 节点，综合全部信息输出 1周/1月 最终涨跌评级、观察位与证伪条件。
- `graph.py`：装配并编译完整 `StateGraph(ResearchState)`。

### 4. 确定性金融数据与指标引擎（`app/data/`）
- `symbol_resolver.py`：A 股股票简称、代码、市场后缀消歧与校验。
- `market_provider.py`：盘中实时快照 + 五档盘口抓取；**强制前复权（`adjust="qfq"`）**日/周 K 线拉取（AkShare 主源 + BaoStock 备源互备）。
- `indicators.py`：基于 `pandas-ta` 本地确定性计算 `MA`、`MACD`、`RSI`、`KDJ`、`BOLL`、`ATR(14)` 与阶段极值点。
- `fundamental_provider.py`：标准化提取三大财务报表核心指标及现成 `PE-TTM`、`PB`、总市值。
- `capital_news_provider.py`：主力资金流、两融、股东户数、巨潮资讯官方公告、东财研报与财联社电报抓取（强制校验时间戳，剔除百家号等无源软文）。
- `snapshot_builder.py`：组装不可变 `EvidenceSnapshot`（编号 `E01..En`）与 300 字《核心事实底表》。

### 5. 工具层、业务服务层、数据模型、契约与公共底座
- `app/tools/`：`registry.py`（严格限制仅 STEP 01 可获取采集工具）、`executor.py`（统一执行件：Schema 校验、超时退避重试、主备切换、会话幂等缓存、`MISSING` 缺失标记）、`stock_tools.py`（对接 `data/` 的薄封装）。
- `app/services/`：`research.py`（研究会话事务与编排驱动）、`exporter.py`（Markdown / HTML / JSON 报告导出）、`events.py`（SSE 阶段事件推送）、`monitor.py`（追踪与健康指标查询）。
- `app/models/`：`session.py`、`execution.py`、`trace.py`。
- `app/schemas/`：`research.py`、`evidence.py`、`agents.py`、`monitor.py`。
- `app/core/`：`llm_gateway.py`、`retry.py`、`tracing.py`、`exceptions.py`。
- `app/prompts/`：`intent_collector.md`、`supervisor.md`、`subagents.md`、`quality_gate.md`、`debate.md`、`verdict.md`。

---

## 二、核心数据库表结构规划

兼顾 SQLite（本地单文件开发）与 PostgreSQL（生产部署，JSON 字段自动映射为 `JSONB`）：

| 领域 | 规划表名 | 核心字段与职责说明 |
| :--- | :--- | :--- |
| **会话与证据快照** | `research_sessions` | `id`, `query`, `symbol`, `stock_name`, `horizon` (`1w` / `1m`), `debate_rounds`, `reanalysis_count`, `status` (`running` / `completed` / `failed` / `cancelled`), `trace_id`, `created_at`, `completed_at` |
| | `evidence_snapshots` | `id` (如 `SNAP-001`), `session_id`, `fact_sheet_json` (300字核心事实底表), `evidences_json` (`E01..En` 完整只读证据明细与信源时间戳), `missing_fields` (缺失维度列表) |
| **智能体执行明细** | `subagent_runs` | `id`, `session_id`, `attempt_round` (第几次重分析), `agent_id` (`technical` / `fundamental` 等), `assigned_task`, `assigned_evidence_ids`, `local_context_hash`, `report_json` (含观点、信号与 `cited_evidence_ids`), `duration_ms` |
| | `quality_reviews` | `id`, `session_id`, `attempt_round`, `passed` (Boolean), `issues_json` (数值冲突/无源断言明细), `retry_agents` (打回需重跑的子 Agent 列表), `created_at` |
| | `debate_rounds` | `id`, `session_id`, `round_no`, `speaker` (`bull` / `bear`), `argument_text`, `rebuttal_points_json`, `cited_evidence_ids`, `created_at` |
| | `verdict_reports` | `id`, `session_id`, `direction_rating` (`看涨`/`震荡偏强`/`中性震荡`/`震荡偏弱`/`看跌`), `confidence`, `key_levels_json` (支撑/阻力/证伪位), `bull_factors_json`, `bear_factors_json`, `markdown_content`, `created_at` |
| **全链路可观测** | `traces` | `trace_id`, `session_id`, `symbol`, `horizon`, `total_duration_ms`, `total_tokens`, `reanalysis_triggered`, `has_model_fallback`, `status` |
| | `trace_spans` | `span_id`, `trace_id`, `parent_span_id`, `stage_name`, `node_name`, `model_used`, `fallback_from`, `start_offset_ms`, `duration_ms`, `tokens_used`, `metadata_json` |

---

## 三、核心 HTTP / SSE API 接口规划

| 模块 | 方法与路径 | 说明 |
| :--- | :--- | :--- |
| **投研执行流** | `POST /api/research/stream` | 提交股票涨跌研判需求，通过 SSE 实时推送 7 阶段状态、主管选人结果、子 Agent 产出、审核回环提示、多空逐轮辩论与最终裁决 |
| | `POST /api/research/{session_id}/cancel` | 协作式中止正在运行的研究任务 |
| **会话与透视** | `GET /api/sessions` | 获取历史研究任务列表（含标的、周期、最终评级与状态） |
| | `GET /api/sessions/{session_id}` | 获取单次研究完整详情（含初审报告、质量审核记录、多空辩论全记录与最终裁决） |
| | `GET /api/sessions/{session_id}/snapshot` | 检视本次任务冻结的只读 `EvidenceSnapshot`（`E01..En`）与《核心事实底表》 |
| | `GET /api/sessions/{session_id}/subagents/{agent_id}` | 透视检视指定子 Agent 当时的**独立局部输入上下文**与结构化输出（验证上下文隔离） |
| **报告导出** | `GET /api/reports/{session_id}/export?format=md\|html\|json` | 导出并下载带完整证据溯源角标的最终投研报告 |
| **监控面板** | `GET /api/monitor/overview` | 查询三档模型网关健康度、熔断状态、数据源成功率与平均端到端耗时 |
| | `GET /api/monitor/traces` / `GET /api/monitor/traces/{trace_id}` | 查询最近研究任务 Trace 列表与单次任务节点级 Span 瀑布流 |

---

## 四、金融数据准确性与防幻觉四条工程铁律

1. **K 线与指标强制前复权（`adjust="qfq"`）**：任何技术趋势与支撑阻力计算必须基于前复权价格序列，并在《核心事实底表》显式记录近期是否有除权除息事件，彻底杜绝分红送转缺口被误判为股价暴跌。
2. **估值直接取官方口径**：滚动市盈率（`PE-TTM`）、市净率（`PB`）与总市值直接读取交易所/东财标准化字段，禁止让大模型用当前股价除以历史未摊薄 EPS。
3. **资讯信源白名单与时间戳强校验**：公告与快讯仅采集**巨潮资讯官方公告、东财正规个股研报/资讯、财联社电报**，每条证据必须携带精确到日/分的发布时间；无发布时间或自媒体营销号内容在 `data/` 层直接丢弃。
4. **缺失显式标记 + 质量门控双重拦截**：接口获取失败的字段标记为 `MISSING`，若任何子 Agent 对 `MISSING` 维度编造具体数字，`quality_gate.py` 直接判定审核不通过并打回重写。

---

## 五、离线效果评估体系（`backend/evals/`）

每次迭代提示词、数据源规则或切换主备模型后，通过 5 套独立基准集做回归验证：

1. **`eval_intent.py`（`datasets/intent.jsonl`）**：评估股票简称/代码模糊消歧准确率、`1w` / `1m` 周期识别准确率及违规指令拦截率。
2. **`eval_collector.py`（`datasets/collector.jsonl`）**：评估含近期分红送转样本的前复权指标计算零误差率、双源故障切换成功率及缺失字段显式标记率。
3. **`eval_supervisor.py`（`datasets/supervisor.jsonl`）**：评估不同周期（1周短线 vs 1月波段）与重分析打回场景下，主管动态启用子 Agent 组合与分配局部 `evidence_ids` 的合理性。
4. **`eval_quality_gate.py`（`datasets/quality_gate.jsonl`）**：构造掺入“价格写错 / 拿未复权前高当目标价 / 无 `[E0x]` 证据空谈”的测试报告，评估质量门控的幻觉拦截召回率（目标 `>= 95%`）。
5. **`eval_end_to_end.py`（`datasets/end_to_end.jsonl`）**：评估完整工作流的最终报告证据溯源覆盖率、多空辩论有效交锋率、平均耗时与单次任务 Token 成本，评估结果输出至 `evals/results/`。
