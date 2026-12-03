import os
import yaml
from config import BASE_DIR,MEM_AGENT_SKILLS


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

        prompt = "\n【系统技能库（渐进式披露）】：\n"
        prompt += "你拥有一系列专项技能。当你发现当前任务需要特定领域的知识或流程时，请**严格遵守以下步骤**：\n"
        prompt += "1. 先根据下方描述，匹配最合适的技能。\n"
        prompt += "2. **必须**调用 `fs_read` 工具读取该技能的说明书（路径格式：`memory/agent/skills/技能名/SKILL.md`），切勿盲目瞎猜！\n"
        prompt += "3. 按照该说明书中的指引，按需用 `fs_read` 查阅该技能目录下的其他子文件，或用 `run_shell` 执行相关脚本。\n\n"

        prompt += "可用技能列表：\n"
        for s in self.skills_meta:
            desc_text = s.get("description") or s.get("desc") or "无描述"
            prompt += f"- {s['name']}: {desc_text}\n"

        return prompt


# 全局单例
skill_router = SkillRouter()