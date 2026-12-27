# extensions/toolchain/mcp_host.py
from core.logger import log
from extensions.toolchain.external_tool_loader import (
    get_cached_external_tools,
    get_external_plugins_tools,
)
from extensions.toolchain.local_tool_adapter import get_custom_tools

__all__ = [
    "get_custom_tools",
    "get_external_plugins_tools",
    "get_cached_external_tools",
    "get_all_active_tools",
    "get_all_active_tools_cached",
    "ToolProvider",
]


def _is_cloud_mode() -> bool:
    """当前是否云端模式（走统一配置，失败回退静态常量）。"""
    try:
        from core.config import get_config
        return bool(get_config().get("is_cloud", True))
    except Exception:
        from extensions.native.system.config import IS_CLOUD
        return IS_CLOUD


def _apply_profile_tool_filter(tools: list) -> list:
    try:
        from core.config import get_config
        cfg = get_config()
    except Exception:
        return tools
    allowed = cfg.get("allowed_tools")
    blocked = cfg.get("blocked_tools") or []
    if allowed is not None:
        allowed_set = set(allowed)
        tools = [t for t in tools if t.name in allowed_set]
    if blocked:
        blocked_set = set(blocked)
        tools = [t for t in tools if t.name not in blocked_set]
    return tools


def get_all_active_tools(user_query: str = ""):
    custom_tools = get_custom_tools()
    standard_tools = get_cached_external_tools()
    blocked_names = ["write_file", "edit_file", "read_file"]
    valid_standard_tools = [t for t in standard_tools if t.name not in blocked_names]

    active_tools = custom_tools + valid_standard_tools
    log.info(
        f"  -> [MCP Host] 本轮共装载了 {len(active_tools)} 个工具"
        f"（本地 {len(custom_tools)} + 外部 {len(valid_standard_tools)}）"
    )

    if not _is_cloud_mode():
        blocked_for_local = ["run_shell", "python_execute", "call_api"]
        filtered_custom = [t for t in custom_tools if t.name not in blocked_for_local]
        filtered_standard = [t for t in valid_standard_tools if t.name not in blocked_for_local]
        return _apply_profile_tool_filter(filtered_custom + filtered_standard)

    return _apply_profile_tool_filter(active_tools)


def get_all_active_tools_cached(user_query: str = ""):
    custom_tools = get_custom_tools()
    standard_tools = get_cached_external_tools()
    blocked_names = ["write_file", "edit_file", "read_file"]
    valid_standard_tools = [t for t in standard_tools if t.name not in blocked_names]

    active_tools = custom_tools + valid_standard_tools

    if not _is_cloud_mode():
        blocked_for_local = ["run_shell", "python_execute", "call_api"]
        filtered_custom = [t for t in custom_tools if t.name not in blocked_for_local]
        filtered_standard = [t for t in valid_standard_tools if t.name not in blocked_for_local]
        return _apply_profile_tool_filter(filtered_custom + filtered_standard)

    return _apply_profile_tool_filter(active_tools)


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

    # ---- 工具语义契约实现（内核通过 getattr 探测调用）----

    def repeat_signature(self, tool_name: str, args: dict) -> str:
        """
        结构指纹：用于重复调用检测。
        - call_api: method + host + path
        - fs_read/write/append/list: 路径
        - run_shell: 首段命令
        - python_execute: code 前 200 字符 md5
        - 其他: 全参数 md5
        """
        import hashlib
        import json as _json
        import urllib.parse
        try:
            if tool_name == "call_api":
                url = args.get("url", "") or ""
                method = (args.get("method") or "GET").upper()
                parsed = urllib.parse.urlparse(url)
                host = (parsed.hostname or "").lower()
                path = parsed.path or ""
                return f"call_api::{method}::{host}{path}"
            if tool_name in ("fs_read", "fs_write", "fs_append", "fs_list"):
                p = args.get("filepath") or args.get("dir_path") or ""
                return f"{tool_name}::{p}"
            if tool_name == "run_shell":
                cmd = (args.get("command") or "").strip().split()
                return f"run_shell::{cmd[0].lower() if cmd else ''}"
            if tool_name == "python_execute":
                code = (args.get("code") or "")[:200]
                return f"python_execute::{hashlib.md5(code.encode('utf-8')).hexdigest()[:12]}"
            sig_str = _json.dumps(args, ensure_ascii=False, sort_keys=True)
            return f"{tool_name}::{hashlib.md5(sig_str.encode('utf-8')).hexdigest()[:12]}"
        except Exception:
            return f"{tool_name}::{str(args)[:80]}"

    def is_terminal_tool(self, tool_name: str) -> bool:
        """finish_task 是任务终止工具。"""
        return tool_name == "finish_task"
