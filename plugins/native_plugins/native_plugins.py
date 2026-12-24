# plugins/native_plugins/native_plugins.py
import os

from core.registry import service, get
from core.native.paths import PathService
from core.native.context_manager import ContextManager
from core.native.graph_builder import build_react_graph
from core.mcp_engine.mcp_host import (
    get_all_active_tools,
    get_external_plugins_tools,
    ToolProvider,
)
from core.mcp_engine.mcp_client import MCPClient

from plugins.native_plugins.native.workspace import LocalFileWorkspace
from plugins.native_plugins.native.skill_router import SkillRouter
from plugins.native_plugins.native.memory_store import MemoryStore
from plugins.native_plugins.native.env_provider import EnvProvider
from plugins.native_plugins.native.sandbox import LocalSandbox
from plugins.native_plugins.native.prompt_provider import PromptProvider
from plugins.native_plugins.native.tokenizer import Tokenizer
from plugins.native_plugins.native.llm_provider import LLMProvider
from plugins.native_plugins.native.context_compressor import ContextCompressor
from plugins.native_plugins.native.profile_provider import ProfileProvider


@service("system.paths")
def build_paths():
    return PathService()


@service("system.workspace")
def build_workspace():
    return LocalFileWorkspace(get("system.paths"))


@service("skill.router")
def build_skill_router():
    return SkillRouter(get("system.paths"))


@service("memory.store")
def build_memory_store():
    return MemoryStore(get("system.workspace"))


@service("context.packer")
def build_context_packer():
    return ContextManager().pack_for_agent


@service("llm.provider")
def build_llm_provider():
    return LLMProvider()


@service("tool.provider")
def build_tool_provider():
    return ToolProvider()


@service("tool.external_loader")
def build_external_loader():
    async def load():
        return await get_external_plugins_tools()
    return load


@service("mcp.client")
def build_mcp_client():
    return MCPClient()


@service("graph.builder")
def build_graph():
    return build_react_graph()


@service("system.env")
def build_env_provider():
    return EnvProvider()


@service("system.sandbox")
def build_sandbox():
    return LocalSandbox()


@service("system.prompt_provider")
def build_prompt_provider():
    return PromptProvider()


@service("system.tokenizer")
def build_tokenizer():
    return Tokenizer(get("system.paths"))

@service("context.compressor")
def build_context_compressor():
    return ContextCompressor()

@service("system.profile")
def build_profile_provider():
    return ProfileProvider()