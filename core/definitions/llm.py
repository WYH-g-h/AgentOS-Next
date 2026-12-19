# core/definitions/llm.py
from typing import Protocol, runtime_checkable, Any

@runtime_checkable
class LLMProtocol(Protocol):
    def bind_tools(self, tools: list) -> Any: ...
    async def ainvoke(self, messages: list) -> Any: ...