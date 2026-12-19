"""
智能体执行明细、质量审核、多空辩论与最终裁决表模型（占位文件）
包含：
- subagent_runs：记录主管动态启用的子 Agent ID、分配的 evidence_ids、独立局部输入摘要与输出报告；
- quality_reviews：记录每轮汇总判断（通过/驳回）的事实核对结果与打回修正指令；
- debate_rounds：记录看涨 Agent 与看跌 Agent 逐轮交互发言及引用的证据角标；
- verdict_reports：记录裁决判断 Agent 的最终方向结论、置信度、观察价位与导出文件路径。
"""
