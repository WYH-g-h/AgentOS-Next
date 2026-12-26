# extensions/native/system/llm_models.py
"""
模型注册表：内置默认模型 + 可选 <base_dir>/config/models.json 覆盖/追加。
条目字段：
  provider: openai_compat | ollama
  model: 实际模型名
  base_url / api_key_env / temperature / max_tokens（openai_compat）
  num_ctx（ollama）
"""
import os
import json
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
            with open(path, "r", encoding="utf-8") as f:
                extra = json.load(f)
            if isinstance(extra, dict):
                models.update(extra)
    except Exception:
        pass
    return models


MODELS = load_models()