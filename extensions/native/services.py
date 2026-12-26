# extensions/native/services.py
from core.registry import service, get
from core.context import ContextManager
from core.graph import build_react_graph
from core.definitions import keys

from extensions.native.system.paths import PathService
from extensions.native.memory.workspace import LocalFileWorkspace
from extensions.native.context.skill_router import SkillRouter
from extensions.native.memory.memory_store import MemoryStore
from extensions.native.system.env_provider import EnvProvider
from extensions.native.sandbox.sandbox import LocalSandbox
from extensions.native.context.prompt_provider import PromptProvider
from extensions.native.system.tokenizer import Tokenizer
from extensions.native.llm.llm_provider import LLMProvider
from extensions.native.context.context_compressor import ContextCompressor
from extensions.native.system.profile_provider import ProfileProvider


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


@service(keys.CONFIG)
def build_config():
    from extensions.native.system.config import NATIVE_CONF, IS_CLOUD, MAX_AGENT_STEPS
    cfg = dict(NATIVE_CONF)
    cfg["is_cloud"] = IS_CLOUD
    cfg["max_agent_steps"] = MAX_AGENT_STEPS
    return cfg