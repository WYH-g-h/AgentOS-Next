# extensions/native/system/paths.py
import os
import sys

from core.paths_util import find_base_dir, frozen_base_dir, is_frozen


class PathService:
    def __init__(self, base_dir: str | None = None, workspace_dir: str | None = None):
        # ---- base_dir ----
        if base_dir is None:
            base_dir = os.environ.get("AGENT_BASE_DIR")
        if base_dir is None:
            if is_frozen():
                base_dir = frozen_base_dir()
            else:
                base_dir = find_base_dir(os.path.dirname(os.path.abspath(__file__)))
        self.base_dir = os.path.abspath(base_dir)

        # ---- workspace_dir ----
        if workspace_dir is None:
            if is_frozen() and not os.environ.get("AGENT_WORKSPACE_DIR"):
                workspace_dir = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "workspace")
            else:
                workspace_dir = os.environ.get("AGENT_WORKSPACE_DIR") or os.path.join(self.base_dir, "workspace")
        self.workspace_dir = os.path.abspath(workspace_dir)
        os.makedirs(self.workspace_dir, exist_ok=True)

        # ---- 记忆分区（给模型读写） ----
        self.memory_dir = os.path.join(self.workspace_dir, "memory")
        self.mem_resources_dir = os.path.join(self.memory_dir, "resources")
        self.mem_user_dir = os.path.join(self.memory_dir, "user")
        self.mem_daily_logs = os.path.join(self.memory_dir, "daily_logs")
        self.mem_agent_dir = os.path.join(self.memory_dir, "agent")
        self.mem_agent_skills = os.path.join(self.mem_agent_dir, "skills")
        self.mem_agent_mems = os.path.join(self.mem_agent_dir, "memories")
        self.mem_agent_lessons = os.path.join(self.mem_agent_dir, "lessons")
        self.mcp_registry_file = os.path.join(self.memory_dir, "mcp_registry.json")
        self.sandbox_policy_file = os.path.join(self.memory_dir, "sandbox_policy.json")
        self.outputs_dir = os.path.join(self.workspace_dir, "outputs")

        # ---- 运行时状态（系统内部，模型不可通过 fs_* 访问） ----
        self.runtime_dir = os.path.join(self.workspace_dir, ".runtime")

        # ---- 代码/资源位置 ----
        self.assets_dir = os.path.join(self.base_dir, "assets")
        self.skills_seed_dir = os.path.join(self.base_dir, "skills")
        self.extensions_dir = os.path.join(self.base_dir, "extensions")
        self.toolchain_dir = os.path.join(self.extensions_dir, "toolchain")
        self.mcp_server_script = os.path.join(self.toolchain_dir, "mcp_server.py")
        self.tokenizer_file = os.path.join(self.assets_dir, "cl100k_base.tiktoken")
        self.config_dir = os.path.join(self.base_dir, "config")
        self.permissions_file = os.path.join(self.config_dir, "permissions.json")
        self.profiles_file = os.path.join(self.config_dir, "profiles.json")

    def ensure_sys_path(self):
        if self.base_dir not in sys.path:
            sys.path.insert(0, self.base_dir)

    def workspace_path(self, *parts: str) -> str:
        return os.path.join(self.workspace_dir, *parts)
