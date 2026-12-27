# tests/test_config_resolution.py
"""
配置解析优先级验证：env > profile > 部署文件 > 内核默认。
"""
import os

import pytest


def test_resolve_config_has_core_fields(rt):
    """resolve_config() 返回扁平 dict，含内核预算 + profile 接点 + env 覆盖字段。"""
    from core.config import get_config
    cfg = get_config()
    # 内核预算字段
    for k in ("history_token_budget", "max_tools_per_turn", "tool_output_limit",
              "recursion_limit", "prompt_limit", "max_agent_steps", "is_cloud"):
        assert k in cfg, f"config 缺少字段 {k}"
    # profile 接点字段（可能为 None，但 key 存在）
    for k in ("model", "path_mode", "allowed_tools", "blocked_tools",
              "system_prompt_extra", "soft_limit", "hard_limit"):
        assert k in cfg, f"config 缺少字段 {k}"
    # system_prompt 大文本应被 pop 掉
    assert "system_prompt" not in cfg, "system_prompt 不应在 config dict 里"


def test_env_overrides_profile(rt):
    """
    env > profile：AGENT_MAX_STEPS 覆盖 profile 的（profile 没有该字段时用默认，
    env 设了则应生效）。用 monkeypatch 改 env，验证 get_config() 现算读到新值。
    """
    from core.config import get_config
    old = os.environ.get("AGENT_MAX_STEPS")
    try:
        os.environ["AGENT_MAX_STEPS"] = "99"
        cfg = get_config()
        assert cfg["max_agent_steps"] == 99, f"env 覆盖失败: {cfg['max_agent_steps']}"
    finally:
        if old is None:
            os.environ.pop("AGENT_MAX_STEPS", None)
        else:
            os.environ["AGENT_MAX_STEPS"] = old


def test_compress_threshold_env_override(rt):
    """AGENT_COMPRESS_SOFT_LIMIT/HARD_LIMIT env 覆盖压缩阈值。"""
    from core.config import get_config
    old_soft = os.environ.get("AGENT_COMPRESS_SOFT_LIMIT")
    old_hard = os.environ.get("AGENT_COMPRESS_HARD_LIMIT")
    try:
        os.environ["AGENT_COMPRESS_SOFT_LIMIT"] = "1234"
        os.environ["AGENT_COMPRESS_HARD_LIMIT"] = "5678"
        cfg = get_config()
        assert cfg["soft_limit"] == 1234
        assert cfg["hard_limit"] == 5678
    finally:
        if old_soft is None:
            os.environ.pop("AGENT_COMPRESS_SOFT_LIMIT", None)
        else:
            os.environ["AGENT_COMPRESS_SOFT_LIMIT"] = old_soft
        if old_hard is None:
            os.environ.pop("AGENT_COMPRESS_HARD_LIMIT", None)
        else:
            os.environ["AGENT_COMPRESS_HARD_LIMIT"] = old_hard


def test_dynamic_config_reflects_profile_switch(rt):
    """
    切 profile 后 get_config() 现算应反映新 profile 的字段
    （如 chat-strict 的 path_mode=workspace、allowed_tools 非空）。
    """
    from core.registry import get
    prof = get("system.profile")
    orig_id = prof.current_id()
    try:
        prof.switch("chat-strict")
        from core.config import get_config
        cfg = get_config()
        assert cfg["path_mode"] == "workspace", f"profile path_mode 未生效: {cfg['path_mode']}"
        assert cfg["allowed_tools"] is not None, "chat-strict 应有 allowed_tools 白名单"
        # history_token_budget=4000 → soft_limit=4000, hard_limit=6000
        assert cfg["soft_limit"] == 4000
        assert cfg["hard_limit"] == 6000
    finally:
        if orig_id:
            prof.switch(orig_id)


def test_kernel_fallback_without_system_config():
    """
    无 system.config 服务时，core.config.get_config() 走内核默认（读 env）。
    子进程跑，避免污染 registry。
    """
    import os
    import subprocess
    import sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = (
        "import os\n"
        "os.environ['USE_CLOUD_MODEL'] = 'false'\n"
        "os.environ['AGENT_MAX_STEPS'] = '7'\n"
        "from core.config import get_config\n"
        "cfg = get_config()\n"
        "print('IS_CLOUD', cfg['is_cloud'])\n"
        "print('MAX_STEPS', cfg['max_agent_steps'])\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=root, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "IS_CLOUD False" in proc.stdout, f"内核默认未读 env USE_CLOUD_MODEL: {proc.stdout}"
    assert "MAX_STEPS 7" in proc.stdout, f"内核默认未读 env AGENT_MAX_STEPS: {proc.stdout}"
