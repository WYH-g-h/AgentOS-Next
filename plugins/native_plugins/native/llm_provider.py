# plugins/native_plugins/native/llm_provider.py
import os
from core.logger import log
from core.registry import get
from core.native.llm_models import MODELS
from core.native.config import DEFAULT_MODEL


class LLMProvider:
    def __init__(self):
        self._instances = {}

    def _resolve_name(self, name=None):
        if name: return name
        if DEFAULT_MODEL: return DEFAULT_MODEL  # 环境变量优先
        try:
            prof = get("system.profile").current()
            if prof.get("model"): return prof["model"]
        except Exception:
            pass
        return next(iter(MODELS.keys()), "deepseek-chat")

    def get(self, name: str | None = None):
        name = self._resolve_name(name)
        if name in self._instances:
            return self._instances[name]

        cfg = MODELS.get(name)
        if not cfg:
            log.warning(f"  -> ⚠️ [LLM] 未知模型 '{name}'，回退到默认")
            fallback_name = self._resolve_name(None)
            cfg = MODELS.get(fallback_name) or next(iter(MODELS.values()))
            name = fallback_name

        provider = cfg.get("provider", "openai_compat")
        try:
            if provider == "ollama":
                from langchain_ollama import ChatOllama
                inst = ChatOllama(
                    model=cfg.get("model", name),
                    num_ctx=cfg.get("num_ctx", 8192),
                )
            else:
                from langchain_openai import ChatOpenAI
                inst = ChatOpenAI(
                    model=cfg.get("model", name),
                    api_key=os.environ.get(cfg.get("api_key_env", "DEEPSEEK_API_KEY"), ""),
                    base_url=cfg.get("base_url", "https://api.deepseek.com"),
                    temperature=cfg.get("temperature", 0.1),
                    max_tokens=cfg.get("max_tokens", 4096),
                )
        except Exception as e:
            log.error(f"  -> ❌ [LLM] 构造模型 '{name}' 失败: {e}")
            raise

        # 可选防呆：实例应具备 bind_tools / ainvoke（LangChain 模型天然有）
        if not (hasattr(inst, "bind_tools") and hasattr(inst, "ainvoke")):
            log.warning(f"  -> ⚠️ [LLM] 模型实例 '{name}' 缺少 bind_tools/ainvoke 方法")

        self._instances[name] = inst
        log.info(f"  -> 🧠 [LLM] 已加载模型: {name}（provider={provider}）")
        return inst

    def list(self) -> list[str]:
        return list(MODELS.keys())

    def reload(self):
        self._instances.clear()