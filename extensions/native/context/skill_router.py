# plugins/native_plugins/native/skill_router.py
"""
技能路由：只扫描种子技能目录（仓库 skills/，随仓库分发），
生成 system prompt 里的稳定技能列表。
运行时技能（memory/agent/skills/）不进 system prompt，靠模型按需 fs_read。
"""
import os
import yaml

from extensions.native.system.config import PROMPTS
from core.definitions.skill_router import SkillRouterProtocol
from core.logger import log


class SkillRouter(SkillRouterProtocol):
    def __init__(self, paths):
        self.paths = paths

    def _scan_seed_skills(self) -> list[dict]:
        seed_dir = self.paths.skills_seed_dir
        if not os.path.exists(seed_dir):
            return []

        skills_meta = []
        try:
            entries = os.listdir(seed_dir)
        except Exception:
            return []

        for folder in entries:
            skill_md = os.path.join(seed_dir, folder, "SKILL.md")
            if not os.path.exists(skill_md):
                continue
            try:
                with open(skill_md, "r", encoding="utf-8") as f:
                    content = f.read()
                if content.startswith("---"):
                    parts = content.split("---", 2)
                    if len(parts) >= 3:
                        meta = yaml.safe_load(parts[1]) or {}
                        skills_meta.append({
                            "name": meta.get("name", folder),
                            "description": meta.get("description", "无描述"),
                        })
            except Exception as e:
                log.warning(f"  -> ⚠️ [SkillRouter] 读取种子技能 {folder} 失败: {e}")
        return skills_meta

    def get_metadata_prompt(self):
        skills_meta = self._scan_seed_skills()
        if not skills_meta:
            return ""

        lines = [PROMPTS["skill_prompt_header"].rstrip("\n")]
        for s in skills_meta:
            lines.append(f"- {s['name']}: {s['description']}")
        lines.append(PROMPTS["skill_prompt_footer"].rstrip("\n"))
        return "\n".join(lines)