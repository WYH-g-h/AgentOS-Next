# tests/test_config_sources.py
"""配置来源追踪（resolve_config_with_sources）验证。"""
import os


def test_sources_structure(rt):
    from extensions.native.system.config import resolve_config_with_sources
    d = resolve_config_with_sources()
    # 每个字段是 {value, source}
    for k, v in d.items():
        assert isinstance(v, dict), f"{k} 应是 dict"
        assert "value" in v and "source" in v
        assert v["source"] in ("env", "profile", "default")


def test_source_env_override(rt):
    from extensions.native.system.config import resolve_config_with_sources
    old = os.environ.get("AGENT_MAX_STEPS")
    try:
        os.environ["AGENT_MAX_STEPS"] = "77"
        d = resolve_config_with_sources()
        assert d["max_agent_steps"]["value"] == 77
        assert d["max_agent_steps"]["source"] == "env"
    finally:
        if old is None:
            os.environ.pop("AGENT_MAX_STEPS", None)
        else:
            os.environ["AGENT_MAX_STEPS"] = old


def test_source_profile_override(rt):
    """切 profile 后，profile 覆盖的字段 source 应为 profile。"""
    from core.registry import get
    from extensions.native.system.config import resolve_config_with_sources
    prof = get("system.profile")
    orig = prof.current_id()
    try:
        prof.switch("chat-strict")   # chat-strict 有 path_mode=workspace / history_token_budget=4000
        d = resolve_config_with_sources()
        assert d["path_mode"]["source"] == "profile"
        assert d["soft_limit"]["source"] == "profile"
    finally:
        if orig:
            prof.switch(orig)
