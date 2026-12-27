# core/definitions/skill_router.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class SkillRouterProtocol(Protocol):
    def get_metadata_prompt(self) -> str: ...
