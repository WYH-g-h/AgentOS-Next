# core/definitions/llm_provider.py
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LLMProviderProtocol(Protocol):
    """
    模型工厂契约。

    get(name) 返回的模型实例应具备（LangChain BaseChatModel 接口）：
      - bind_tools(tools: list) -> 可绑定工具的模型对象
      - async ainvoke(messages: list) -> AIMessage（或带 content/tool_calls 的对象）

    非 LangChain 的自研适配器需自行保证这两个方法存在。
    """
    def get(self, name: str | None = ...) -> Any: ...
    def list(self) -> list[str]: ...

    # ---- 以下为可选语义方法：内核通过 getattr 探测，缺失时用默认回退 ----

    def extract_reasoning(self, msg) -> str | None:
        """
        从 AIMessage 提取推理过程文本（reasoning_content）。
        默认回退（内核）：读 additional_kwargs / response_metadata 的 reasoning_content。
        其他 provider（如 Claude thinking blocks）可覆写。
        """
        ...
