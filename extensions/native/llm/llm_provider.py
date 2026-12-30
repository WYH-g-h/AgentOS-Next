# extensions/native/llm/llm_provider.py
import os

from core.logger import log
from extensions.native.system.llm_models import get_models


class LLMProvider:
    def __init__(self):
        # 不缓存模型实例：ChatOpenAI 内部的 httpx.AsyncClient 会绑定创建时的
        # event loop，跨轮复用会导致 "Event loop is closed"。每次 get() 新建。
        pass

    def _resolve_name(self, name=None):
        if name:
            return name
        from core.config import get_config
        cfg_model = get_config().get("model")
        if cfg_model:
            return cfg_model
        return next(iter(get_models().keys()), "deepseek-chat")

    def get(self, name: str | None = None):
        models = get_models()
        name = self._resolve_name(name)
        cfg = models.get(name)
        if not cfg:
            log.warning(f"  -> ⚠️ [LLM] 未知模型 '{name}'，回退到默认")
            fallback_name = self._resolve_name(None)
            cfg = models.get(fallback_name) or next(iter(models.values()))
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

        log.info(f"  -> 🧠 [LLM] 已加载模型: {name}（provider={provider}，每次新建，不缓存）")
        return inst

    def list(self) -> list[str]:
        return list(get_models())

    def reload(self):
        pass  # 无缓存可清

    def current_name(self) -> str | None:
        try:
            return self._resolve_name(None)
        except Exception:
            return None

    def extract_reasoning(self, msg) -> str | None:
        """
        从 AIMessage 提取推理过程（reasoning_content）。
        默认读 additional_kwargs / response_metadata 的 reasoning_content
        （deepseek-reasoner 约定）。其他 provider 可覆写。
        """
        try:
            ak = getattr(msg, "additional_kwargs", {}) or {}
            if ak.get("reasoning_content"):
                return str(ak["reasoning_content"])
            rm = getattr(msg, "response_metadata", {}) or {}
            if rm.get("reasoning_content"):
                return str(rm["reasoning_content"])
        except Exception:
            pass
        return None

    def list_detail(self) -> dict:
        """
        模型列表详情：{current: 当前模型名, models: [{name, provider, model, context_window, current}]}
        供 /models 接口用（收口：不再让 api_server 直接 import MODELS）。
        """
        from extensions.native.system.llm_models import get_models
        models = get_models()
        current_name = None
        try:
            current_name = self._resolve_name(None)
        except Exception:
            pass
        items = []
        for name, cfg in models.items():
            items.append({
                "name": name,
                "provider": cfg.get("provider"),
                "model": cfg.get("model"),
                "context_window": cfg.get("context_window") or cfg.get("num_ctx"),
                "current": name == current_name,
            })
        return {"current": current_name, "models": items}
