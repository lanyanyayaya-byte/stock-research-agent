"""
预定义专业子 Agent 注册表（占位文件）
负责：在系统启动时提前实例化并注册所有专项分析子 Agent（technical / fundamental / catalyst / sentiment），
向主管 Agent 暴露各子 Agent 的能力描述与适用周期标签，统一禁用外部网络工具（tools=[]），确保只基于分配的只读快照证据推理。
"""
