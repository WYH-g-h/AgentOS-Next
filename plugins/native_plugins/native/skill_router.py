from core.native.config import PROMPTS
from core.definitions.skill_router import SkillRouterProtocol


class SkillRouter(SkillRouterProtocol):
    """技能路由：每次动态取 workspace.list_skills()（内部 mtime 缓存）。"""

    def __init__(self, workspace):
        self.workspace = workspace

    def get_metadata_prompt(self):
        """生成注入给大模型的极简技能目录"""
        skills_meta = self.workspace.list_skills()
        if not skills_meta:
            return ""

        prompt = PROMPTS['skill_prompt']
        for s in skills_meta:
            desc_text = s.get("description") or s.get("desc") or "无描述"
            prompt += f"- {s['name']}: {desc_text}\n"

        return prompt