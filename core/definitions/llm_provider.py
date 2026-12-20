# core/definitions/llm_provider.py
from typing import Protocol, runtime_checkable, Any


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