from pydantic import create_model
from langchain_core.tools import StructuredTool
import asyncio
import os
import json
from config import MCP_REGISTRY_FILE,IS_CLOUD

#双client
from core.mcp.mcp_client import mcp_client_instance
from langchain_mcp_adapters.client import MultiServerMCPClient

_standard_tools_cache = None


def send_mcp_request(req_dict):
    return mcp_client_instance.send_request(req_dict)

def get_custom_tools():
    """获取当前激活的工具，并转换成大模型能用的异步格式"""
    res = send_mcp_request({"action": "list_tools"})
    if res.get("status") != "success":
        return []

    lc_tools = []
    for t in res.get("tools", []):
        fields = {}
        props = t["parameters"].get("properties", {})
        required = t["parameters"].get("required", [])

        for p_name, p_info in props.items():
            type_map = {"string": str, "integer": int, "number": float, "boolean": bool}
            py_type = type_map.get(p_info.get("type"), str)
            if p_name in required:
                fields[p_name] = (py_type, ...)
            else:
                server_default = p_info.get("default", None)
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
        print(f"  -> [MCP Host] 读取插件注册表失败: {e}")
        return []

    print(f"  -> [MCP Host] 检测到 {len(servers_config)} 个外部插件，正在连接...")
    client = MultiServerMCPClient(servers_config)

    try:
        tools = await client.get_tools()
        print(f"  -> [MCP Host] 拉取到 {len(tools)} 个外部工具并已缓存。")
        _standard_tools_cache = tools
        return tools
    except Exception as e:
        print(f"  -> [MCP Host] 拉取外部插件工具失败: {e}")
        return []


def get_all_active_tools(user_query: str = ""):
    """
    🌟 终极合并接口：彻底放弃语义路由，把所有的工具（本地+外部）直接给大模型。
    """
    custom_tools = get_custom_tools()

    # 尝试获取外部工具（用缓存兜底，不会每次等）
    try:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            standard_tools = _standard_tools_cache or []
        else:
            standard_tools = asyncio.run(get_external_plugins_tools())
    except Exception:
        standard_tools = _standard_tools_cache or []

    # 剔除外部容易冲突的工具（如果你需要）
    blocked_names = ["write_file", "edit_file", "read_file"]
    valid_standard_tools = [t for t in standard_tools if t.name not in blocked_names]

    # 合并工具列表
    active_tools = custom_tools + valid_standard_tools
    print(
        f"  -> [MCP Host] 本轮共装载了 {len(active_tools)} 个工具（本地 {len(custom_tools)} + 外部 {len(valid_standard_tools)}）")

    if not IS_CLOUD:
        blocked_for_local = ["mcp_install_plugin", "mcp_list_plugins", "run_shell"]
        # 甚至你可以只给它留 fs_read, fs_write, fs_list, get_current_date
        custom_tools = [t for t in custom_tools if t.name not in blocked_for_local]
        # 直接返回，不加载外部 MCP
        return custom_tools

    return active_tools