# core/definitions/tokenizer.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class TokenizerProtocol(Protocol):
    def count(self, text) -> int: ...
    def encode(self, text: str) -> list[int]: ...
