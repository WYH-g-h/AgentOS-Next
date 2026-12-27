# core/definitions/paths.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class PathServiceProtocol(Protocol):
    base_dir: str
    workspace_dir: str
    memory_dir: str
    runtime_dir: str
    outputs_dir: str
    mem_agent_skills: str
    mcp_registry_file: str
    sandbox_policy_file: str

    def ensure_sys_path(self) -> None: ...
    def workspace_path(self, *parts: str) -> str: ...
