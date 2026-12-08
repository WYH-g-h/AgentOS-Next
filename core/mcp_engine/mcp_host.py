from pydantic import create_model
from langchain_core.tools import StructuredTool
import os
import json
from config import MCP_REGISTRY_FILE,IS_CLOUD
from core.logger import log
import typing

#双client
from core.mcp_engine.mcp_client import mcp_client_instance
from langchain_mcp_adapters.client import MultiServerMCPClient

_standard_tools_cache = None


def send_mcp_request(req_dict):
    return mcp_client_instance.send_request(req_dict)

def get_custom_tools():
    """获取当前激活的工具，并转换成大模型能用的异步格式"""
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
            # 1. 完善基础类型映射
            type_map = {
                "string": str,
                "integer": int,
                "number": float,
                "boolean": bool,
                "array": list,
                "object": dict
            }
            py_type = type_map.get(p_info.get("type"), str)

            # 2. 区分必填和选填
            if p_name in required:
                fields[p_name] = (py_type, ...)
            else:
                server_default = p_info.get("default", None)
                # 如果默认值是 None，把类型变成 Optional（允许 None）
                if server_default is None:
                    fields[p_name] = (typing.Optional[py_type], None)
                else:
                    fields[p_name] = (py_type, server_default)

        ArgsSchema = create_model(f"{t['name']}_args", **fields) if fields else None

        # 将执行函数改为异步
        def create_exec_func(tool_name):
            async def _exec(**kwargs):
                print(f"  -> [MCP通信] 正在调用 {tool_name}，参数: {kwargs}")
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
    """从 JSON 注册表中读取外部插件并拉取工具（带全局缓存）"""
    global _standard_tools_cache

    if _standard_tools_cache is not None:
        return _standard_tools_cache

    if not os.path.exists(MCP_REGISTRY_FILE):
        return []

    try:
        with open(MCP_REGISTRY_FILE, 'r', encoding='utf-8') as f:
            servers_config = json.load(f)
            if not servers_config:
                return []
    except Exception as e:
        log.error(f"  -> [MCP Host] 读取插件注册表失败: {e}")
        return []

    log.info(f"  -> [MCP Host] 检测到 {len(servers_config)} 个外部插件，正在连接...")
    client = MultiServerMCPClient(servers_config)

    try:
        tools = await client.get_tools()
        log.info(f"  -> [MCP Host] 拉取到 {len(tools)} 个外部工具并已缓存。")
        _standard_tools_cache = tools
        return tools
    except Exception as e:
        log.error(f"  -> [MCP Host] 拉取外部插件工具失败: {e}")
        return []


def get_all_active_tools(user_query: str = ""):
    """
    终极合并接口：彻底放弃语义路由，把所有的工具（本地+外部）直接给大模型。
    """
    custom_tools = get_custom_tools()
    # 外部工具交给调用方 await ensure_external_tools() 后再合并
    standard_tools = _standard_tools_cache or []
    # 剔除外部容易冲突的工具
    blocked_names = ["write_file", "edit_file", "read_file"]
    valid_standard_tools = [t for t in standard_tools if t.name not in blocked_names]

    # 合并工具列表
    active_tools = custom_tools + valid_standard_tools
    log.info(f"  -> [MCP Host] 本轮共装载了 {len(active_tools)} 个工具（本地 {len(custom_tools)} + 外部 {len(valid_standard_tools)}）")

    if not IS_CLOUD:
        blocked_for_local = ["mcp_install_plugin", "mcp_list_plugins", "run_shell"]
        custom_tools = [t for t in custom_tools if t.name not in blocked_for_local]
        return custom_tools

    return active_tools