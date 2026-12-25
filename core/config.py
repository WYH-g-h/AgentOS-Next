# core/config.py
"""内核默认配置（无扩展时 fallback）。扩展可注册 system.config 服务覆盖。"""
from core.registry import get
from core.definitions import keys

DEFAULT_RECURSION_LIMIT = 60
DEFAULT_MAX_TOOLS_PER_TURN = 15
DEFAULT_TOOL_OUTPUT_LIMIT = 15000
DEFAULT_HISTORY_TOKEN_BUDGET = 100000
DEFAULT_PROMPT_LIMIT = 4000
DEFAULT_MAX_AGENT_STEPS = 25
DEFAULT_IS_CLOUD = True


def get_config() -> dict:
    try:
        cfg = get(keys.CONFIG)
        if isinstance(cfg, dict):
            return cfg
    except Exception:
        pass
    return {
        "recursion_limit": DEFAULT_RECURSION_LIMIT,
        "max_tools_per_turn": DEFAULT_MAX_TOOLS_PER_TURN,
        "tool_output_limit": DEFAULT_TOOL_OUTPUT_LIMIT,
        "history_token_budget": DEFAULT_HISTORY_TOKEN_BUDGET,
        "prompt_limit": DEFAULT_PROMPT_LIMIT,
        "max_agent_steps": DEFAULT_MAX_AGENT_STEPS,
        "is_cloud": DEFAULT_IS_CLOUD,
    }