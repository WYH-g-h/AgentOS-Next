import os
import yaml
from config import PROMPTS


class SkillRouter:
    # 技能扫描
    def __init__(self, workspace):
        self.workspace = workspace
        self.skills_meta = self.workspace.list_skills()

    def get_metadata_prompt(self):
        """生成注入给大模型的极简技能目录"""
        if not self.skills_meta:
            return ""

        prompt = PROMPTS['skill_prompt']
        for s in self.skills_meta:
            desc_text = s.get("description") or s.get("desc") or "无描述"
            prompt += f"- {s['name']}: {desc_text}\n"

        return prompt
