# extensions/toolchain/external_tool_loader.py
import asyncio
import json
import os

from langchain_mcp_adapters.client import MultiServerMCPClient

from core.logger import log
from extensions.native.system.paths import PathService

_standard_tools_cache = None
_standard_tools_mtime = -1
_paths = PathService()
MCP_REGISTRY_FILE = _paths.mcp_registry_file
# 外部 MCP 连接超时（秒）；env 可覆盖，默认 10
_EXTERNAL_CONNECT_TIMEOUT = int(os.environ.get("AGENT_EXTERNAL_MCP_TIMEOUT", "10"))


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
        with open(MCP_REGISTRY_FILE, encoding="utf-8") as f:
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
        tools = await asyncio.wait_for(client.get_tools(), timeout=_EXTERNAL_CONNECT_TIMEOUT)
        log.info(f"  -> [MCP Host] 拉取到 {len(tools)} 个外部工具并已缓存。")
        _standard_tools_cache = tools
        _standard_tools_mtime = mtime
        return tools
    except TimeoutError:
        log.error(f"  -> [MCP Host] 拉取外部插件工具超时（{_EXTERNAL_CONNECT_TIMEOUT}s）")
        _standard_tools_cache = []
        _standard_tools_mtime = mtime
        return []
    except Exception as e:
        log.error(f"  -> [MCP Host] 拉取外部插件工具失败: {e}")
        _standard_tools_cache = []
        _standard_tools_mtime = mtime
        return []


def get_cached_external_tools():
    """同步获取当前外部工具缓存（不触发连接）。"""
    return _standard_tools_cache or []
