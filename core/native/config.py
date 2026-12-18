# core/native/config.py
"""
原生引擎配置。分区：
1. 模式选择（IS_CLOUD）
2. 提示词（PROMPTS）
3. 上下文/工具预算（MODE_CONFIG / NATIVE_CONF）
4. 运行时执行策略（TIME_LIMIT / MAX_AGENT_STEPS / SENSITIVE_KEYS）
"""
import os


# ==========================================
# 1. 模式选择
# ==========================================

def _is_cloud() -> bool:
    raw = os.environ.get("USE_CLOUD_MODEL", "true").strip().lower()
    return raw in ("1", "true", "yes", "on")


IS_CLOUD = _is_cloud()
CURRENT_MODE = "cloud" if IS_CLOUD else "local"


# ==========================================
# 2. 提示词
# ==========================================

PROMPTS = {
    "system_prompt": """...（同现在，略）...""",
    "system_prompt_local": """...""",
    "skill_prompt": """...""",
}


# ==========================================
# 3. 上下文/工具预算（按模式）
# ==========================================

MODE_CONFIG = {
    "cloud": {
        "history_token_budget": 100000,
        "inject_memory_index": True,
        "index_max_chars": 1000,
        "max_tools_per_turn": 15,
        "tool_output_limit": 15000,
        "recursion_limit": 60,
        "prompt_limit": 4000,
        "system_prompt": PROMPTS["system_prompt"],
    },
    "local": {
        "history_token_budget": 3000,
        "inject_memory_index": False,
        "index_max_chars": 0,
        "max_tools_per_turn": 2,
        "tool_output_limit": 1000,
        "recursion_limit": 30,
        "prompt_limit": 1000,
        "system_prompt": PROMPTS["system_prompt_local"],
    },
}

NATIVE_CONF = MODE_CONFIG[CURRENT_MODE]


# ==========================================
# 4. 运行时执行策略
# ==========================================

# 单次工具/命令执行超时（秒）
TIME_LIMIT = int(os.environ.get("AGENT_TIME_LIMIT", "120"))

# Agent 软步数上限（should_continue 用）
MAX_AGENT_STEPS = int(os.environ.get("AGENT_MAX_STEPS", "25"))

# 子进程环境变量脱敏清单（mcp_client 启动子进程时 pop 掉）
SENSITIVE_KEYS = tuple(
    k.strip()
    for k in os.environ.get("AGENT_SENSITIVE_KEYS", "").split(",")
    if k.strip()
) or ("GITHUB_TOKEN", "WEATHER_API_KEY", "DEEPSEEK_API_KEY")