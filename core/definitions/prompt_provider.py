# core/definitions/prompt_provider.py
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class PromptProviderProtocol(Protocol):
    def build_system_prompt(self) -> tuple[str, Any]: ...
