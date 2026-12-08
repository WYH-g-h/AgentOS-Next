import os
import json
import shutil
from config import (
    BASE_DIR, MEMORY_DIR, MEM_USER_DIR, MEM_DAILY_LOGS, MEM_RESOURCES_DIR,
    MEM_AGENT_DIR, MEM_AGENT_SKILLS, MEM_AGENT_MEMS, MEM_AGENT_LESSONS,
    OUTPUTS_DIR, MCP_REGISTRY_FILE
)
from core.logger import log

class LocalFileWorkspace:
    def __init__(self):
        self.memory_dir = MEMORY_DIR
        self.sessions_dir = os.path.join(MEMORY_DIR, "sessions")
        self.traces_dir = os.path.join(MEMORY_DIR, "traces")

    def init_environment(self):
        """【原 bootstrap 职责】初始化工作区环境"""
        log.info("  -> 📁 [Workspace] 确保工作区目录与基础文件就绪...")
        self._init_directories()
        self._init_basic_files()
        self._sync_seed_skills()

    def read_index(self) -> str:
        """【原 context_manager 职责】读取全局记忆索引"""
        index_path = os.path.join(self.memory_dir, "index.md")
        if os.path.exists(index_path):
            with open(index_path, 'r', encoding='utf-8') as f:
                return f.read()
        return ""

    def list_skills(self) -> list:
        """【原 skill_router 职责】扫描技能元数据"""
        import yaml
        skills_meta = []
        if not os.path.exists(MEM_AGENT_SKILLS):
            return skills_meta
        for folder in os.listdir(MEM_AGENT_SKILLS):
            skill_md = os.path.join(MEM_AGENT_SKILLS, folder, 'SKILL.md')
            if os.path.exists(skill_md):
                with open(skill_md, 'r', encoding='utf-8') as f:
                    content = f.read()
                    if content.startswith("---"):
                        parts = content.split("---", 2)
                        if len(parts) >= 3:
                            try:
                                meta = yaml.safe_load(parts[1])
                                skills_meta.append({"name": meta.get("name", folder),
                                                    "description": meta.get("description", '无描述')})
                            except:
                                pass
        return skills_meta


    def _init_directories(self):
        """建全所有记忆文件夹（取代了 config.py 里的 os.makedirs）"""
        dirs = [
            MEMORY_DIR,
            MEM_USER_DIR,
            MEM_DAILY_LOGS,
            MEM_RESOURCES_DIR,
            MEM_AGENT_DIR,
            MEM_AGENT_SKILLS,
            MEM_AGENT_MEMS,
            MEM_AGENT_LESSONS,
            self.sessions_dir,
            self.traces_dir,
            OUTPUTS_DIR,
        ]
        for d in dirs:
            if not os.path.exists(d):
                os.makedirs(d, exist_ok=True)
                log.info(f"  -> 📁 [Workspace] 创建目录: {d}")

    def _init_basic_files(self):
        """物理兜底：只建默认的数据文件（如果不存在才创建，绝不覆盖已有内容）"""
        files_to_init = {
            os.path.join(MEM_USER_DIR, "profile.md"): "# 👤 用户画像\n\n- 暂无记录。\n",
            os.path.join(MEM_USER_DIR, "preferences.md"): "# 🎯 用户偏好\n\n- 暂无记录。\n",
            os.path.join(MEMORY_DIR, "index.md"): """# 🧠 记忆库总索引 (Memory Master Index)
    
    ## 1. 用户画像与偏好 (user/)
    - 包含：`user/profile.md` (基本信息), `user/preferences.md` (沟通偏好)。
    
    ## 2. Agent 自身经验 (agent/)
    - 包含：`agent/skills/` (技能库), `agent/lessons/` (经验教训), `agent/memories/` (长期事实与长任务进度)。
    
    ## 3. 外部知识与资源 (resources/)
    - 当前资源子索引：请查阅 `resources/index.md`。
    
    ## 4. 每日日志 (daily_logs/)
    - 按 YYYY-MM-DD.md 格式存放。
    （提示：为保持上下文精简，此处仅为顶层导航。若需查找具体文件，请先查看子目录下的 index.md）
    """,
            # 分区子索引
            os.path.join(MEM_RESOURCES_DIR, "index.md"): "# 📂 外部资源索引\n\n- 暂无资料。\n",
            os.path.join(MEM_AGENT_MEMS, "index.md"): "# 🧠 长期事实索引\n\n- 暂无记录。\n",
            os.path.join(MEM_AGENT_LESSONS, "index.md"): "# 💡 经验教训索引\n\n- 暂无记录。\n",
        }

        for filepath, default_content in files_to_init.items():
            if not os.path.exists(filepath):
                os.makedirs(os.path.dirname(filepath), exist_ok=True)
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(default_content)
                    log.info(f"  -> 📁 [Workspace] 初始化索引文件: {filepath}")

        if not os.path.exists(MCP_REGISTRY_FILE):
            with open(MCP_REGISTRY_FILE, "w", encoding="utf-8") as f:
                json.dump({}, f, ensure_ascii=False, indent=2)
                log.info(f"  -> 📁 [Workspace] 初始化官方mcp注册表")

    def _sync_seed_skills(self):
        """将代码库根目录的种子技能库，增量同步到工作区（只补缺，不覆盖）"""
        seed_dir = os.path.join(BASE_DIR, "skills")
        target_dir = MEM_AGENT_SKILLS

        if not os.path.exists(seed_dir):
            return

        for skill_name in os.listdir(seed_dir):
            src_skill = os.path.join(seed_dir, skill_name)
            dst_skill = os.path.join(target_dir, skill_name)
            if os.path.isdir(src_skill) and not os.path.exists(dst_skill):
                try:
                    shutil.copytree(src_skill, dst_skill)
                    log.info(f"  -> 🌱 [记忆库] 已注入种子技能: {skill_name}")
                except Exception as e:
                    log.warning(f"  -> ⚠️ [记忆库] 注入种子技能 {skill_name} 失败: {e}")