# core/definitions/context_compressor.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class ContextCompressorProtocol(Protocol):
    def compress(self, messages: list, query: str = "") -> list:
        """返回压缩后的消息列表（不修改入参）。"""
        ...
