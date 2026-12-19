"""
多智能体结构化推理输出契约（占位文件）
定义：
- IntentParseResult：意图识别输出的标的、周期（1w/1m）、采集计划与合规标记；
- SupervisorPlan：主管动态选择的子 Agent 列表、各自子任务描述与分配的 evidence_ids；
- SubAgentReport：预定义子 Agent 输出的维度观点、信号强弱与强制关联的 cited_evidence_ids；
- QualityGateDecision：汇总审核通过布尔值、不通过原因及需重派的子 Agent 列表；
- DebateTurn：看涨/看跌 Agent 单轮立论与针对性反驳结构；
- FinalVerdict：裁决判断 Agent 输出的涨跌评级、置信度、核心多空依据、关键观察位与逻辑证伪条件。
"""
