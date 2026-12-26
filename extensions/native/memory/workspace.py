# extensions/native/memory/workspace
import os
import json
import shutil
import yaml
from extensions.native.system.paths import PathService
from core.logger import log
from core.definitions.workspace import WorkspaceProtocol


class LocalFileWorkspace(WorkspaceProtocol):
    def __init__(self, paths: PathService | None = None):
        self.paths = paths or PathService()
        self.memory_dir   = self.paths.memory_dir
        self.runtime_dir  = self.paths.runtime_dir
        self._skills_cache = None
        self._skills_mtime = -1

    def init_environment(self):
        """【原 bootstrap 职责】初始化工作区环境"""
        log.info("  -> 📁 [Workspace] 确保工作区目录与基础文件就绪...")
        self._init_directories()
        self._init_basic_files()
        self._sync_seed_skills()

    def read_index(self) -> str:
        """读取全局记忆索引"""
        index_path = os.path.join(self.memory_dir, "index.md")
        if os.path.exists(index_path):
            with open(index_path, 'r', encoding='utf-8') as f:
                return f.read()
        return ""

    def list_skills(self) -> list:
        """扫描技能元数据（按 SKILL.md 目录 mtime 缓存失效）。"""
        skills_root = self.paths.mem_agent_skills
        if not os.path.exists(skills_root):
            self._skills_cache = []
            self._skills_mtime = -1
            return []

        # 用技能根目录 mtime + 各 SKILL.md mtime 做指纹
        try:
            root_mtime = os.path.getmtime(skills_root)
        except Exception:
            root_mtime = 0
        skill_mtimes = []
        for folder in os.listdir(skills_root):
            skill_md = os.path.join(skills_root, folder, 'SKILL.md')
            if os.path.exists(skill_md):
                try:
                    skill_mtimes.append((folder, os.path.getmtime(skill_md)))
                except Exception:
                    pass
        fingerprint = (root_mtime, tuple(sorted(skill_mtimes)))

        if self._skills_cache is not None and fingerprint == self._skills_mtime:
            return self._skills_cache

        skills_meta = []
        for folder in os.listdir(skills_root):
            skill_md = os.path.join(skills_root, folder, 'SKILL.md')
            if os.path.exists(skill_md):
                with open(skill_md, 'r', encoding='utf-8') as f:
                    content = f.read()
                    if content.startswith("---"):
                        parts = content.split("---", 2)
                        if len(parts) >= 3:
                            try:
                                meta = yaml.safe_load(parts[1])
                                skills_meta.append({
                                    "name": meta.get("name", folder),
                                    "description": meta.get("description", '无描述')
                                })
                            except Exception:
                                pass
        self._skills_cache = skills_meta
        self._skills_mtime = fingerprint
        return skills_meta

    # ==========================================
    # 内部初始化
    # ==========================================

    def _init_directories(self):
        p = self.paths
        dirs = [
            p.memory_dir,
            p.mem_user_dir,
            p.mem_daily_logs,
            p.mem_resources_dir,
            p.mem_agent_dir,
            p.mem_agent_skills,
            p.mem_agent_mems,
            p.mem_agent_lessons,
            p.outputs_dir,
            p.runtime_dir,
        ]
        for d in dirs:
            if not os.path.exists(d):
                os.makedirs(d, exist_ok=True)
                log.info(f"  -> 📁 [Workspace] 创建目录: {d}")

    def _init_basic_files(self):
        p = self.paths
        index_default = """# 🧠 记忆库总索引 (Memory Master Index)

## 1. 用户画像与偏好 (user/)
- 包含：`user/profile.md` (基本信息), `user/preferences.md` (沟通偏好)。

## 2. Agent 自身经验 (agent/)
- 包含：`agent/skills/` (技能库), `agent/lessons/` (经验教训), `agent/memories/` (长期事实与长任务进度)。

## 3. 外部知识与资源 (resources/)
- 当前资源子索引：请查阅 `resources/index.md`。

## 4. 每日日志 (daily_logs/)
- 按 YYYY-MM-DD.md 格式存放。

## 5. 系统策略文件（可直接编辑，改完下次生效）
- `memory/sandbox_policy.json`：沙箱白名单扩展。结构：
  `{"extra_allowed_commands": ["ffmpeg"], "extra_allowed_domains": ["api.example.com"]}`
  （仅做追加，不能移除默认白名单和黑名单）
- `memory/mcp_registry.json`：外部 MCP 插件注册表，编辑后下轮自动生效。

（提示：为保持上下文精简，此处仅为顶层导航。若需查找具体文件，请先查看子目录下的 index.md）
"""

        files_to_init = {
            os.path.join(p.mem_user_dir, "profile.md"): "# 👤 用户画像\n\n- 暂无记录。\n",
            os.path.join(p.mem_user_dir, "preferences.md"): "# 🎯 用户偏好\n\n- 暂无记录。\n",
            os.path.join(p.memory_dir, "index.md"): index_default,
            os.path.join(p.mem_resources_dir, "index.md"): "# 📂 外部资源索引\n\n- 暂无资料。\n",
            os.path.join(p.mem_agent_mems, "index.md"): "# 🧠 长期事实索引\n\n- 暂无记录。\n",
            os.path.join(p.mem_agent_lessons, "index.md"): "# 💡 经验教训索引\n\n- 暂无记录。\n",
        }

        for filepath, default_content in files_to_init.items():
            if not os.path.exists(filepath):
                os.makedirs(os.path.dirname(filepath), exist_ok=True)
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(default_content)
                    log.info(f"  -> 📁 [Workspace] 初始化索引文件: {filepath}")


        if not os.path.exists(p.mcp_registry_file):
            os.makedirs(os.path.dirname(p.mcp_registry_file), exist_ok=True)
            with open(p.mcp_registry_file, "w", encoding="utf-8") as f:
                json.dump({}, f, ensure_ascii=False, indent=2)
                log.info("  -> 📁 [Workspace] 初始化官方mcp注册表")
        # 初始化沙箱策略扩展文件（空扩展，模型可编辑追加白名单）
        if not os.path.exists(p.sandbox_policy_file):
            os.makedirs(os.path.dirname(p.sandbox_policy_file), exist_ok=True)
            with open(p.sandbox_policy_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "extra_allowed_commands": [],
                        "extra_allowed_domains": [],
                        "extra_allowed_methods": [],
                    },
                    f, ensure_ascii=False, indent=2
                )
            log.info("  -> 📁 [Workspace] 初始化沙箱策略文件: sandbox_policy.json")

    def _sync_seed_skills(self):
        """将种子技能库增量同步到工作区（只补缺，不覆盖）"""
        seed_dir = self.paths.skills_seed_dir
        target_dir = self.paths.mem_agent_skills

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