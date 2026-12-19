"""
全局配置管理（占位文件）
负责：基于 pydantic-settings 统一加载环境变量，包含：
1. PRIMARY / FAST / FALLBACK 三档模型供应商、Model 名称、Base URL 与超时配置；
2. 工作流安全阀参数（MAX_REANALYSIS_RETRIES 汇总不通过最大重分析次数、DEFAULT_DEBATE_ROUNDS 默认多空辩论轮次）；
3. 工具执行超时、熔断器失败阈值与全链路追踪（本地 Trace 表 + LangSmith）开关。
"""
