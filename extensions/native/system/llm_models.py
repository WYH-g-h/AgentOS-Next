# extensions/native/system/llm_models.py
"""
模型注册表：内置默认模型 + 可选 <base_dir>/config/models.json 覆盖/追加。
条目字段：
  provider: openai_compat | ollama
  model: 实际模型名
  base_url / api_key_env / temperature / max_tokens（openai_compat）
  num_ctx（ollama）
  context_window: 上下文窗口（用于压缩阈值）

热刷新：config/models.json 按 mtime 检查，改动后下次 get_models() 生效（不重启）。
"""
import json
import os

from extensions.native.system.paths import PathService

DEFAULT_MODELS = {
    "deepseek-chat": {
        "provider": "openai_compat",
        "model": "deepseek-chat",
        "base_url": "https://api.deepseek.com",
        "api_key_env": "DEEPSEEK_API_KEY",
        "temperature": 0.1,
        "max_tokens": 4096,
        "context_window": 1048576,
    },
    "deepseek-reasoner": {
        "provider": "openai_compat",
        "model": "deepseek-reasoner",
        "base_url": "https://api.deepseek.com",
        "api_key_env": "DEEPSEEK_API_KEY",
        "temperature": 0.1,
        "max_tokens": 4096,
        "context_window": 1048576,
    },
    "deepseek-v4-flash-vision-exp": {
        "provider": "openai_compat",
        "model": "deepseek-v4-flash-vision-exp",
        "base_url": "https://api.deepseek.com",
        "api_key_env": "DEEPSEEK_API_KEY",
        "temperature": 0.1,
        "max_tokens": 4096,
        "context_window": 1048576,
    },
    "gpt-4o-mini": {
        "provider": "openai_compat",
        "model": "gpt-4o-mini",
        "base_url": "https://api.openai.com/v1",
        "api_key_env": "OPENAI_API_KEY",
        "temperature": 0.1,
        "max_tokens": 4096,
        "context_window": 128000,
    },
    "qwen3.5:9b": {
        "provider": "ollama",
        "model": "qwen3.5:9b",
        "num_ctx": 8192,
        "context_window": 8192,
    },
}


def load_models() -> dict:
    models = dict(DEFAULT_MODELS)
    try:
        base = PathService().base_dir
        path = os.path.join(base, "config", "models.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                extra = json.load(f)
            if isinstance(extra, dict):
                models.update(extra)
    except Exception:
        pass
    return models


# ---- 热刷新：按 models.json mtime 缓存 ----
_models_cache: dict | None = None
_models_mtime: float = -1


def _models_file_path() -> str:
    return os.path.join(PathService().base_dir, "config", "models.json")


def get_models() -> dict:
    """热刷新版：config/models.json mtime 变则重载。无变化返回缓存。"""
    global _models_cache, _models_mtime
    try:
        path = _models_file_path()
        mtime = os.path.getmtime(path) if os.path.exists(path) else -1
    except Exception:
        mtime = -1
    if _models_cache is not None and mtime == _models_mtime:
        return _models_cache
    _models_cache = load_models()
    _models_mtime = mtime
    return _models_cache


# 兼容旧引用：启动时加载一次的常量（热刷新请用 get_models()）
MODELS = get_models()
