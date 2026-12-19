"""
全局共享状态定义 ResearchState（占位文件）
负责：定义 LangGraph 状态图全局黑板字段及并发归约器（Reducer）：
1. 用户原始需求、解析后的标准股票代码（symbol）、研判周期（horizon: '1w' | '1m'）与任务偏好；
2. 不可变只读数据快照（evidence_snapshot: 含 E01..En 证据字典）与 300 字《核心事实底表（fact_sheet）》；
3. 主管 Agent 动态生成的任务分配表（assignments: 被激活的子 Agent ID、专属子问题与分配的 evidence_ids）；
4. 子 Agent 并行写回的分析报告字典（analyst_reports: 采用 operator.or_ / 自定义合并 Reducer 避免并发覆盖）；
5. 汇总判断（质量门控）状态（quality_passed、review_feedback 驳回修正意见、reanalysis_count 重分析计数）；
6. 多空辩论共享初审包（verified_dossier）与交互辩论记录（debate_state: round_count、bull_history、bear_history、transcript）；
7. 最终裁决判断结构化报告（final_verdict）与全局追踪标识（trace_id）。
"""
