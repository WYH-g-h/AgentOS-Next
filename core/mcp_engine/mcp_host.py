# core/mcp_engine/mcp_host.py
from core.logger import log
from core.native.config import IS_CLOUD

from core.mcp_engine.local_tool_adapter import get_custom_tools
from core.mcp_engine.external_tool_loader import (
    get_external_plugins_tools,
    get_cached_external_tools,
)

__all__ = [
    "get_custom_tools",
    "get_external_plugins_tools",
    "get_cached_external_tools",
    "get_all_active_tools",
    "get_all_active_tools_cached",
    "ToolProvider",
]


def get_all_active_tools(user_query: str = ""):
    """合并本地 + 外部工具（同步版，外部工具用当前缓存）。"""
    custom_tools = get_custom_tools()
    standard_tools = get_cached_external_tools()
    blocked_names = ["write_file", "edit_file", "read_file"]
    valid_standard_tools = [t for t in standard_tools if t.name not in blocked_names]

    active_tools = custom_tools + valid_standard_tools
    log.info(
        f"  -> [MCP Host] 本轮共装载了 {len(active_tools)} 个工具"
        f"（本地 {len(custom_tools)} + 外部 {len(valid_standard_tools)}）"
    )

    if not IS_CLOUD:
        blocked_for_local = ["run_shell", "python_execute", "call_api"]
        filtered_custom = [t for t in custom_tools if t.name not in blocked_for_local]
        filtered_standard = [t for t in valid_standard_tools if t.name not in blocked_for_local]
        return filtered_custom + filtered_standard

    return active_tools

def get_all_active_tools_cached(user_query: str = ""):
    """
    同步版：只用当前缓存（不触发外部插件重连）。
    供 tools_node 用——工具执行阶段不该阻塞在 30s 的 MCP 重连上。
    """
    custom_tools = get_custom_tools()
    standard_tools = get_cached_external_tools()
    blocked_names = ["write_file", "edit_file", "read_file"]
    valid_standard_tools = [t for t in standard_tools if t.name not in blocked_names]

    active_tools = custom_tools + valid_standard_tools

    if not IS_CLOUD:
        blocked_for_local = ["run_shell", "python_execute", "call_api"]
        filtered_custom = [t for t in custom_tools if t.name not in blocked_for_local]
        filtered_standard = [t for t in valid_standard_tools if t.name not in blocked_for_local]
        return filtered_custom + filtered_standard

    return active_tools


class ToolProvider:
    """
    可刷新的工具提供者：
    - get_tools() 每次先刷新外部插件工具（按 mcp_registry.json mtime 缓存），再合并本地工具。
    - 本地工具 schema 在 local_tool_adapter 里缓存（子进程重启时失效）。
    """

    async def get_tools(self):
        try:
            await get_external_plugins_tools()
        except Exception as e:
            log.error(f"  -> ⚠️ [MCP Host] 刷新外部工具失败: {e}")
        return get_all_active_tools()

    def get_tools_cached(self):
        """同步：只用当前缓存（tools_node 执行阶段用，不阻塞）"""
        return get_all_active_tools_cached()