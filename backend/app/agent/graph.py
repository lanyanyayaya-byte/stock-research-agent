"""
LangGraph 主状态图装配（占位文件）
负责：将全链路节点与条件边编译为可执行 StateGraph(ResearchState)：
START -> intent_collector (意图+ReAct采数)
      -> supervisor (主管动态选人派单)
      ==[Send 并行扇出]==> [预定义专业子 Agent 池 (共享 State, 独立局部上下文)]
      -> quality_gate (汇总判断)
         |-- 不通过 (未超重试上限) --> 回环至 supervisor 重新分析
         |-- 通过 ------------------> bull_agent <==> bear_agent (多轮交互讨论)
                                  --> verdict_agent (裁决判断与导出最终报告) -> END
"""
