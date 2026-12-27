# core/definitions/__init__.py
"""
服务键契约层（Protocol）。
核心（engine / graph_builder / context_manager / toolchain）只依赖这里的协议，
不依赖 plugins/native/ 的具体实现类。换实现（远端沙箱 / S3 workspace / 其他 LLM）
只需写新插件 @service(key, override=True)，核心不动。
"""
