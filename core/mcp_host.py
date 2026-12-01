import os
import sys
from pydantic import create_model
from langchain_core.tools import StructuredTool
import asyncio
import numpy as np
from langchain_ollama import OllamaEmbeddings
from config import BASE_DIR,EXTERNAL_MCP_SERVERS

#双client
from core.mcp_client import mcp_client_instance
from langchain_mcp_adapters.client import MultiServerMCPClient


embeddings_model = OllamaEmbeddings(model="nomic-embed-text:latest")
_standard_tools_cache = None
_tool_vector_cache = {}

def send_mcp_request(req_dict):
    return mcp_client_instance.send_request(req_dict)

def get_cold_tool():
    '''接入到system prompt'''
    cold_tools_hint = ""
    cold_tools_res = send_mcp_request({"action": "list_cold_tools"})
    if cold_tools_res.get("status") == "success":
        cold_tools = cold_tools_res.get("tools", [])
        if cold_tools:
            hint_lines = [f"- {t['name']}: {t['description']}" for t in cold_tools]
            cold_tools_hint = "\n\n【系统冷工具库（需先调用 load_cold_tool 激活）】\n" + "\n".join(hint_lines)

    return cold_tools_hint

def get_custom_tools():
    """获取当前激活的工具，并转换成大模型能用的格式"""
    res = send_mcp_request({"action": "list_tools"})
    if res.get("status") != "success":
        print(f"[警告] 获取工具列表失败: {res.get('result')}")
        return []

    lc_tools = []
    for t in res.get("tools", []):
        fields = {}
        props = t["parameters"].get("properties", {})
        required = t["parameters"].get("required", [])

        # 动态生成参数模型
        for p_name, p_info in props.items():
            type_map = {"string": str, "integer": int, "number": float, "boolean": bool}
            py_type = type_map.get(p_info.get("type"), str)
            if p_name in required:
                fields[p_name] = (py_type, ...)
            else:
                server_default = p_info.get("default", None)
                fields[p_name] = (py_type, server_default)

        # 如果有参数，生成 Pydantic 模型，否则用 None
        ArgsSchema = create_model(f"{t['name']}_args", **fields) if fields else None

        # 定义工具的实际执行逻辑（闭包）
        def create_exec_func(tool_name):
            def _exec(**kwargs):
                print(f"  -> [MCP通信] 正在调用 {tool_name}，参数: {kwargs}")
                resp = send_mcp_request({"action": "call_tool", "tool": tool_name, "args": kwargs})
                if resp.get("status") == "success":
                    return str(resp.get("result"))
                else:
                    return f"[工具执行失败] {resp.get('result')}"

            return _exec

        lc_tools.append(StructuredTool.from_function(
            func=create_exec_func(t["name"]),
            name=t["name"],
            description=t["description"],
            args_schema=ArgsSchema
        ))
    return lc_tools

async def get_standard_tools():
    # 🌟 如果缓存里有，直接秒返回
    global _standard_tools_cache
    if _standard_tools_cache  is not None:
        return _standard_tools_cache

    print("  -> [MCP Client] 首次通过官方 SDK 拉取外部工具（可能需要几分钟）...")
    client = MultiServerMCPClient(EXTERNAL_MCP_SERVERS)
    try:
        tools = await client.get_tools()
        _standard_tools_cache = tools  # 🌟 存入缓存
        print(f"  -> [MCP Client] 拉取到 {len(tools)} 个标准工具，已缓存！")
        return tools
    except Exception as e:
        print(f"  -> [MCP Client] 标准工具拉取失败: {e}")
        _standard_tools_cache=[]
        return []

def cosine_similarity(v1, v2):
    """纯 Numpy 实现的余弦相似度，免装 sklearn"""
    # 展平为一维数组
    v1 = np.array(v1).flatten()
    v2 = np.array(v2).flatten()
    # 计算点积除以模长的乘积
    return np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2))


def get_all_active_tools(user_query: str):
    """🌟 终极合并接口：智能路由，按需加载"""
    custom_tools = get_custom_tools()

    # 1. 尝试获取外部工具
    try:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop and loop.is_running():
            standard_tools = []
        else:
            standard_tools = asyncio.run(get_standard_tools())
    except Exception as e:
        standard_tools = []

    # 2. 🌟 语义路由（核心魔法）
    if not standard_tools:
        return custom_tools  # 如果没有外部工具，直接返回本地的

    print(f"  -> [MCP Host] 正在从 {len(standard_tools)} 个外部工具中智能筛选...")

    # 获取用户问题的向量（每次必算）
    query_vector = np.array(embeddings_model.embed_query(user_query)).reshape(1, -1)

    selected_tools = []
    # 算一算哪些工具的描述和用户的问题最匹配
    for tool in standard_tools:
        if tool.name in ["write_file", "edit_file", "read_file"]:
            continue

        tool_name = tool.name

        # 🌟 核心优化：查缓存！
        if tool_name in _tool_vector_cache:
            tool_vector = _tool_vector_cache[tool_name]
        else:
            tool_desc = f"工具名: {tool.name}。描述: {tool.description}"
            tool_vector = np.array(embeddings_model.embed_query(tool_desc)).reshape(1, -1)
            _tool_vector_cache[tool_name] = tool_vector  # 算过一次就存起来

        # 计算余弦相似度
        similarity = cosine_similarity(query_vector, tool_vector)

        # 🌟 阈值：相似度大于 0.5 才挂载
        if similarity > 0.5:
            selected_tools.append(tool)

    print(f"  -> [MCP Host] 智能筛选完毕！动态挂载了 {len(selected_tools)} 个外部工具。")

    active_tools = custom_tools + selected_tools
    print(f"  -> [MCP Host] 本轮共装载了 {len(custom_tools)} 个本地工具,{len(selected_tools)} 个标准工具")

    return active_tools