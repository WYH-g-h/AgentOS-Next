# core/config.py
"""内核默认配置（无扩展时 fallback）。扩展可注册 system.config 服务覆盖。"""
import os

from core.definitions import keys
from core.logger import log
from core.registry import get

DEFAULT_RECURSION_LIMIT = 60
DEFAULT_MAX_TOOLS_PER_TURN = 15
DEFAULT_TOOL_OUTPUT_LIMIT = 15000
DEFAULT_HISTORY_TOKEN_BUDGET = 100000
DEFAULT_PROMPT_LIMIT = 4000
DEFAULT_MAX_AGENT_STEPS = 25
DEFAULT_IS_CLOUD = True


def _defaults() -> dict:
    raw = os.environ.get("USE_CLOUD_MODEL", "").strip().lower()
    is_cloud = (raw in ("1", "true", "yes", "on")) if raw else DEFAULT_IS_CLOUD
    max_steps_str = os.environ.get("AGENT_MAX_STEPS", "").strip()
    max_steps = int(max_steps_str) if max_steps_str.isdigit() else DEFAULT_MAX_AGENT_STEPS
    return {
        "recursion_limit": DEFAULT_RECURSION_LIMIT,
        "max_tools_per_turn": DEFAULT_MAX_TOOLS_PER_TURN,
        "tool_output_limit": DEFAULT_TOOL_OUTPUT_LIMIT,
        "history_token_budget": DEFAULT_HISTORY_TOKEN_BUDGET,
        "prompt_limit": DEFAULT_PROMPT_LIMIT,
        "max_agent_steps": max_steps,
        "is_cloud": is_cloud,
    }


def get_config() -> dict:
    try:
        cfg = get(keys.CONFIG)
        if callable(cfg):
            cfg = cfg()
        if isinstance(cfg, dict):
            return cfg
    except Exception as e:
        log.debug(f"⚠️ [Config] 读 system.config 失败，回退内核默认: {e}")
    return _defaults()
