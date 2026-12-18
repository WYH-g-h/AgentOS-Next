# core/mcp_engine/mcp_host.py
from pydantic import create_model
from langchain_core.tools import StructuredTool
import os
import json
import typing
import asyncio

from core.logger import log
from core.native.config import IS_CLOUD
from core.native.paths import PathService

from core.mcp_engine.mcp_client import mcp_client_instance
from langchain_mcp_adapters.client import MultiServerMCPClient

_standard_tools_cache = None
_standard_tools_mtime = -1
_paths = PathService()
MCP_REGISTRY_FILE = _paths.mcp_registry_file


def send_mcp_request(req_dict):
    return mcp_client_instance.send_request(req_dict)


def get_custom_tools():
    """获取当前激活的本地工具，并转换成大模型能用的异步格式"""
    res = send_mcp_request({"action": "list_tools"})
    if res.get("status") != "success":
        log.error(f"  -> ❌ [MCP Host] 获取工具失败: {res.get('result')}")
        return []

    lc_tools = []
    for t in res.get("tools", []):
        fields = {}
        props = t["parameters"].get("properties", {})
        required = t["parameters"].get("required", [])

        for p_name, p_info in props.items():
            type_map = {
                "string": str,
                "integer": int,
                "number": float,
                "boolean": bool,
                "array": list,
                "object": dict
            }
            py_type = type_map.get(p_info.get("type"), str)

            if p_name in required:
                fields[p_name] = (py_type, ...)
            else:
                server_default = p_info.get("default", None)
                if server_default is None:
                    fields[p_name] = (typing.Optional[py_type], None)
                else:
                    fields[p_name] = (py_type, server_default)

        ArgsSchema = create_model(f"{t['name']}_args", **fields) if fields else None

        def create_exec_func(tool_name):
            async def _exec(**kwargs):
                # 脱敏敏感参数，避免 token 进日志
                safe_kwargs = {}
                for k, v in kwargs.items():
                    if k.lower() in ("headers_json", "body_json", "api_key", "token", "password", "secret"):
                        safe_kwargs[k] = "***REDACTED***"
                    else:
                        safe_kwargs[k] = v
                print(f"  -> [MCP通信] 正在调用 {tool_name}，参数: {safe_kwargs}")
                resp = send_mcp_request({"action": "call_tool", "tool": tool_name, "args": kwargs})
                if resp.get("status") == "success":
                    return str(resp.get("result"))
                else:
                    return f"[工具执行失败] {resp.get('result')}"
            return _exec

        lc_tools.append(StructuredTool.from_function(
            coroutine=create_exec_func(t["name"]),
            name=t["name"],
            description=t["description"],
            args_schema=ArgsSchema
        ))
    return lc_tools


async def get_external_plugins_tools():
    """从 JSON 注册表读取外部插件工具，按注册表 mtime 缓存失效。"""
    global _standard_tools_cache, _standard_tools_mtime

    if not os.path.exists(MCP_REGISTRY_FILE):
        _standard_tools_cache = None
        _standard_tools_mtime = -1
        return []

    try:
        mtime = os.path.getmtime(MCP_REGISTRY_FILE)
    except Exception:
        return _standard_tools_cache or []

    if _standard_tools_cache is not None and mtime == _standard_tools_mtime:
        return _standard_tools_cache

    try:
        with open(MCP_REGISTRY_FILE, 'r', encoding='utf-8') as f:
            servers_config = json.load(f)
            if not servers_config:
                _standard_tools_cache = []
                _standard_tools_mtime = mtime
                return []
    except Exception as e:
        log.error(f"  -> [MCP Host] 读取插件注册表失败: {e}")
        return _standard_tools_cache or []

    log.info(f"  -> [MCP Host] 检测到 {len(servers_config)} 个外部插件（注册表已变更），正在连接...")
    client = MultiServerMCPClient(servers_config)

    try:
        tools = await asyncio.wait_for(client.get_tools(), timeout=30)
        log.info(f"  -> [MCP Host] 拉取到 {len(tools)} 个外部工具并已缓存。")
        _standard_tools_cache = tools
        _standard_tools_mtime = mtime
        return tools
    except asyncio.TimeoutError:
        log.error("  -> [MCP Host] 拉取外部插件工具超时（30s）")
        _standard_tools_cache = []
        _standard_tools_mtime = mtime
        return []
    except Exception as e:
        log.error(f"  -> [MCP Host] 拉取外部插件工具失败: {e}")
        _standard_tools_cache = []
        _standard_tools_mtime = mtime
        return []


def get_all_active_tools(user_query: str = ""):
    """合并本地 + 外部工具（同步版，外部工具用当前缓存）。"""
    custom_tools = get_custom_tools()
    standard_tools = _standard_tools_cache or []
    blocked_names = ["write_file", "edit_file", "read_file"]
    valid_standard_tools = [t for t in standard_tools if t.name not in blocked_names]

    active_tools = custom_tools + valid_standard_tools
    log.info(f"  -> [MCP Host] 本轮共装载了 {len(active_tools)} 个工具（本地 {len(custom_tools)} + 外部 {len(valid_standard_tools)}）")

    if not IS_CLOUD:
        blocked_for_local = ["run_shell", "python_execute", "call_api"]
        filtered_custom = [t for t in custom_tools if t.name not in blocked_for_local]
        filtered_standard = [t for t in valid_standard_tools if t.name not in blocked_for_local]
        return filtered_custom + filtered_standard

    return active_tools


class ToolProvider:
    """
    可刷新的工具提供者：
    - get_tools() 是 async，每次调用会先刷新外部插件工具（按 mcp_registry.json mtime 缓存），
      再合并本地工具返回最新列表。
    - 解决原 `@service("tool.provider")` 返回 list 首次冻结的问题：
      模型改了 mcp_registry.json 后，下一轮 agent_node 就能看到新外部工具，无需重启。
    """

    async def get_tools(self):
        try:
            await get_external_plugins_tools()
        except Exception as e:
            log.error(f"  -> ⚠️ [MCP Host] 刷新外部工具失败: {e}")
        return get_all_active_tools()