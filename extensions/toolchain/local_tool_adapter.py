# extensions/toolchain/local_tool_adapter.py
from langchain_core.tools import StructuredTool
from pydantic import create_model

from core.definitions.mcp_client import MCPClientProtocol
from core.logger import log
from core.registry import get

_custom_tools_cache = None


def invalidate_custom_tools_cache():
    """供 MCPClient._recover 重启子进程后调用，清缓存。"""
    global _custom_tools_cache
    _custom_tools_cache = None


def _redact_args(kwargs: dict) -> dict:
    """脱敏敏感参数，避免 token 进日志。"""
    safe = {}
    for k, v in kwargs.items():
        if k.lower() in ("headers_json", "body_json", "api_key", "token", "password", "secret"):
            safe[k] = "***REDACTED***"
        else:
            safe[k] = v
    return safe


def get_custom_tools():
    """
    获取当前激活的本地工具，转成 LangChain StructuredTool（带缓存）。
    缓存失效时机：MCPClient 子进程重启（_recover 时调 invalidate_custom_tools_cache）。
    """
    global _custom_tools_cache
    if _custom_tools_cache is not None:
        return _custom_tools_cache

    mcp_client: MCPClientProtocol = get("toolchain.client", expect=MCPClientProtocol)

    res = mcp_client.send_request({"action": "list_tools"})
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
                    fields[p_name] = (py_type | None, None)
                else:
                    fields[p_name] = (py_type, server_default)

        ArgsSchema = create_model(f"{t['name']}_args", **fields) if fields else None

        def create_exec_func(tool_name):
            async def _exec(**kwargs):
                import asyncio
                print(f"  -> [MCP通信] 正在调用 {tool_name}，参数: {_redact_args(kwargs)}")
                resp = await asyncio.to_thread(
                    mcp_client.send_request,
                    {"action": "call_tool", "tool": tool_name, "args": kwargs},
                )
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

    _custom_tools_cache = lc_tools
    return lc_tools
