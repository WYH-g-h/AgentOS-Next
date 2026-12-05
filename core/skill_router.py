import os
import yaml
from config import BASE_DIR,MEM_AGENT_SKILLS,PROMPTS


class SkillRouter:
    def __init__(self):
        self.skills_dir = MEM_AGENT_SKILLS
        self.skills_meta = []
        self.scan_skills()

    def scan_skills(self):
        """扫描 skills 文件夹，只提取 YAML 头部的元数据"""
        if not os.path.exists(self.skills_dir):
            print(f"警告: 找不到 skills 目录 {self.skills_dir}")
            return

        for folder in os.listdir(self.skills_dir):
            folder_path = os.path.join(self.skills_dir, folder)
            if os.path.isdir(folder_path):
                skill_md = os.path.join(folder_path, 'SKILL.md')
                if os.path.exists(skill_md):
                    with open(skill_md, 'r', encoding='utf-8') as f:
                        content = f.read()
                        if content.startswith("---"):
                            parts = content.split("---", 2)
                            if len(parts) >= 3:
                                try:
                                    meta = yaml.safe_load(parts[1])
                                    self.skills_meta.append({
                                        "name": meta.get("name", folder),
                                        "description": meta.get("description", '无描述')
                                    })
                                except Exception as e:
                                    print(f"解析 {folder} 的 YAML 失败：{e}")

    def get_metadata_prompt(self):
        """生成注入给大模型的极简技能目录"""
        if not self.skills_meta:
            return ""

        prompt = PROMPTS.get('skill_prompt')
        for s in self.skills_meta:
            desc_text = s.get("description") or s.get("desc") or "无描述"
            prompt += f"- {s['name']}: {desc_text}\n"

        return prompt


# 全局单例
skill_router = SkillRouter()