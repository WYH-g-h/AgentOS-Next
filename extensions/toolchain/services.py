# extensions/toolchain/services.py
from core.registry import service
from core.definitions import keys
from extensions.toolchain.mcp_host import ToolProvider, get_external_plugins_tools
from extensions.toolchain.mcp_client import MCPClient


@service("tool.provider")
def build_tool_provider():
    return ToolProvider()


@service("tool.external_loader")
def build_external_loader():
    async def load():
        return await get_external_plugins_tools()
    return load


@service("toolchain.client")
def build_mcp_client():
    return MCPClient()