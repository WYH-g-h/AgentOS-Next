# core/definitions/keys.py
"""服务键常量：内核与扩展共用，避免魔法字符串。按前缀分组。"""

# ---- system.*（基础设施）----
PATHS = "system.paths"
WORKSPACE = "system.workspace"
CONFIG = "system.config"
TOKENIZER = "system.tokenizer"
ENV = "system.env"
SANDBOX = "system.sandbox"
PROMPT_PROVIDER = "system.prompt_provider"
PROFILE = "system.profile"
RUNTIME_DB = "system.runtime_db"

# ---- 能力服务 ----
LLM_PROVIDER = "llm.provider"
MEMORY_STORE = "memory.store"
SKILL_ROUTER = "skill.router"
CONTEXT_PACKER = "context.packer"
CONTEXT_COMPRESSOR = "context.compressor"
GRAPH_BUILDER = "graph.builder"

# ---- 工具链 ----
TOOL_PROVIDER = "tool.provider"
TOOL_EXTERNAL_LOADER = "tool.external_loader"
TOOLCHAIN_CLIENT = "toolchain.client"
