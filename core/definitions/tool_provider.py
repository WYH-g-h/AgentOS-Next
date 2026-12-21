# core/definitions/tool_provider.py
from typing import Protocol, runtime_checkable

@runtime_checkable
class ToolProviderProtocol(Protocol):
    async def get_tools(self) -> list: ...

    def get_tools_cached(self) -> list: ...