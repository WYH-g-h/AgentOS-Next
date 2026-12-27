# entrypoints/packages.py
"""入口共享的扩展包清单：组合 harness 的单点定义。
新增/移除扩展只改这里，三个入口共用。"""

ALL = (
    "extensions.native",
    "extensions.toolchain",
    "extensions.tools_native",
    "extensions.external_plugins",
)
