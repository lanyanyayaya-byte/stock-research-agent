"""
FastAPI 应用入口（占位文件）
负责：
1. 初始化 FastAPI 实例、CORS 跨域配置与异步数据库生命周期（lifespan）；
2. 注册 api/ 下的研究流式接口、会话与快照透视接口、报告导出接口及监控面板接口；
3. 挂载全局领域异常处理器（core/exceptions.py）。
"""
