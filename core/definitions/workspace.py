# core/definitions/workspace.py
from typing import Protocol, runtime_checkable

@runtime_checkable
class WorkspaceProtocol(Protocol):
    memory_dir: str
    sessions_dir: str
    traces_dir: str

    def init_environment(self) -> None: ...
    def read_index(self) -> str: ...
    def list_skills(self) -> list: ...