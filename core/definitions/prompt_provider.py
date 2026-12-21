# core/definitions/prompt_provider.py
from typing import Protocol, runtime_checkable, Any

@runtime_checkable
class PromptProviderProtocol(Protocol):
    def build_system_prompt(self) -> tuple[str, Any]: ...