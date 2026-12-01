import os
import json
import yaml
from config import BASE_DIR

class SkillRouter:
    def __init__(self,):
        self.skills_dir=os.path.join(BASE_DIR,'skills')
        self.skills_meta = []
        self.scan_skills()

    def scan_skills(self):
        '''扫描skills文件夹，拿名字和描述'''
        if not os.path.exists(self.skills_dir):
            print(f"警告，找不到skills目录{self.skills_dir}")
            return

        for folder in os.listdir(self.skills_dir):
            folder_path=os.path.join(self.skills_dir,folder)
            if os.path.isdir(folder_path):
                skill_md=os.path.join(folder_path,'SKILL.md')
                if os.path.exists(skill_md):
                    with open(skill_md,'r',encoding='utf-8') as f:
                        content=f.read()
                        if content.startswith("---"):
                            parts=content.split("---",2)
                            if len(parts)>=3:
                                try:
                                    meta=yaml.safe_load(parts[1])
                                    self.skills_meta.append({
                                        "name":meta.get("name",folder),
                                        "description":meta.get("description",'无描述')
                                    })
                                except Exception as e:
                                    print(f"解析{folder}的YAML失败：{e}")

    def get_metadata_prompt(self):
        if not self.skills_meta: return ""
        prompt = "\n【系统技能库（渐进式披露）】：\n"
        prompt += "你拥有一系列专项技能。当你发现当前任务需要特定领域的知识或流程时，请**严格遵守以下步骤**：\n"
        prompt += "1. 先根据下方描述，匹配最合适的技能。\n"
        prompt += "2. **必须**调用 `read_skill_sop` 工具读取该技能的 `SKILL.md` 核心流程，切勿盲目瞎猜！\n"
        prompt += "3. 按照 `SKILL.md` 中的指引，按需调用 `list_skill_files` 或 `read_skill_detail` 获取细节，或调用 `run_skill_script` 执行脚本。\n\n"
        prompt += "可用技能列表：\n"
        for s in self.skills_meta:
            # 🌟 核心修复：不管是 description 还是 desc，统统兼容！
            desc_text = s.get("description") or s.get("desc") or "无描述"
            prompt += f"- {s['name']}: {desc_text}\n"
        return prompt

skill_router=SkillRouter()