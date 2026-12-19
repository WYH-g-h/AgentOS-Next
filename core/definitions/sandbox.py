# core/definitions/sandbox.py
from typing import Protocol, runtime_checkable

@runtime_checkable
class SandboxProtocol(Protocol):
    def confine(self, tool_name: str, args: dict) -> str | None: ...