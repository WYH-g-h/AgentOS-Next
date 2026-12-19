import os
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from core.registry import service, get
from core.native.config import IS_CLOUD
from core.mcp_engine.mcp_host import get_external_plugins_tools, ToolProvider

# 引入纯类
from plugins.native_plugins.native.workspace import LocalFileWorkspace
from plugins.native_plugins.native.skill_router import SkillRouter
from core.native.context_manager import ContextManager
from plugins.native_plugins.native.memory_store import MemoryStore
from core.native.graph_builder import build_react_graph
from plugins.native_plugins.native.env_provider import EnvProvider
from plugins.native_plugins.native.sandbox import LocalSandbox
from plugins.native_plugins.native.prompt_provider import PromptProvider
from core.native.paths import PathService
from plugins.native_plugins.native.tokenizer import Tokenizer
from core.mcp_engine.mcp_client import MCPClient



@service("system.paths")
def build_paths():
    return PathService()

@service("system.workspace")
def build_workspace():
    return LocalFileWorkspace(get("system.paths"))


@service("skill.router")
def build_skill_router():
    return SkillRouter(get("system.workspace"))


@service("memory.store")
def build_memory_store():
    return MemoryStore(get("system.workspace"))


@service("context.packer")
def build_context_packer():
    return ContextManager().pack_for_agent


@service("llm.base")
def build_llm():
    if IS_CLOUD:
        return ChatOpenAI(model="deepseek-chat",
                          api_key=os.environ.get("DEEPSEEK_API_KEY", ""),
                          base_url="https://api.deepseek.com",
                          temperature=0.1,
                          max_tokens=4096
                          )
    return ChatOllama(model="qwen3.5:9b",
                      num_ctx=8192
                      )


@service("mcp.client")
def build_mcp_client():
    return MCPClient()

@service("tool.provider")
def build_tool_provider():
    return ToolProvider()


@service("tool.external_loader")
def build_external_loader():
    async def load():
        return await get_external_plugins_tools()
    return load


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


