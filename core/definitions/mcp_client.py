# core/definitions/mcp_client.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class MCPClientProtocol(Protocol):
    def send_request(self, req_dict: dict, timeout: int | None = ...) -> dict: ...
