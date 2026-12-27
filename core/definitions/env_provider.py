# core/definitions/env_provider.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class EnvProviderProtocol(Protocol):
    def get_secret(self, key: str, default: str = ...) -> str: ...
    def scan_credentials(self) -> dict: ...
