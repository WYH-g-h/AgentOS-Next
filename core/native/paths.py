# core/native/paths.py
import os
import sys


_ANCHORS = ("requirements.txt", "README.md", ".git", "app.py")


def _find_base_dir(start: str) -> str:
    """从 start 向上找，碰到任一锚点即认定为项目根。"""
    cur = os.path.abspath(start)
    while True:
        for name in _ANCHORS:
            if os.path.exists(os.path.join(cur, name)):
                return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError(f"找不到项目根（锚点 {_ANCHORS} 均未命中），起点: {start}")
        cur = parent


class PathService:
    """
    唯一负责“物理路径从哪里来”的服务。
    纯类，不依赖 registry，主进程/子进程均可直接实例化。
    定位优先级：显式参数 > 环境变量 > 锚点向上查找。
    """
    def __init__(self, base_dir: str | None = None, workspace_dir: str | None = None):
        # ---- base_dir ----
        if base_dir is None:
            base_dir = os.environ.get("AGENT_BASE_DIR")
        if base_dir is None:
            base_dir = _find_base_dir(os.path.dirname(os.path.abspath(__file__)))
        self.base_dir = os.path.abspath(base_dir)

        # ---- workspace_dir ----
        if workspace_dir is None:
            workspace_dir = os.environ.get("AGENT_WORKSPACE_DIR") or os.path.join(self.base_dir, "workspace")
        self.workspace_dir = os.path.abspath(workspace_dir)
        os.makedirs(self.workspace_dir, exist_ok=True)

        # ---- 记忆分区 ----
        self.memory_dir         = os.path.join(self.workspace_dir, "memory")
        self.mem_resources_dir  = os.path.join(self.memory_dir, "resources")
        self.mem_user_dir       = os.path.join(self.memory_dir, "user")
        self.mem_daily_logs     = os.path.join(self.memory_dir, "daily_logs")
        self.mem_agent_dir      = os.path.join(self.memory_dir, "agent")
        self.mem_agent_skills   = os.path.join(self.mem_agent_dir, "skills")
        self.mem_agent_mems     = os.path.join(self.mem_agent_dir, "memories")
        self.mem_agent_lessons  = os.path.join(self.mem_agent_dir, "lessons")
        self.mcp_registry_file  = os.path.join(self.memory_dir, "mcp_registry.json")
        self.sandbox_policy_file= os.path.join(self.memory_dir, "sandbox_policy.json")
        self.outputs_dir        = os.path.join(self.workspace_dir, "outputs")
        self.sessions_dir       = os.path.join(self.memory_dir, "sessions")
        self.traces_dir         = os.path.join(self.memory_dir, "traces")
        self.checkpoints_sqlite_file = os.path.join(self.memory_dir, "checkpoints.sqlite")

        # ---- 代码/资源位置 ----
        self.assets_dir         = os.path.join(self.base_dir, "assets")
        self.skills_seed_dir    = os.path.join(self.base_dir, "skills")
        self.core_dir           = os.path.join(self.base_dir, "core")
        self.mcp_engine_dir     = os.path.join(self.core_dir, "mcp_engine")
        self.mcp_server_script  = os.path.join(self.mcp_engine_dir, "mcp_server.py")
        self.tokenizer_file     = os.path.join(self.assets_dir, "cl100k_base.tiktoken")

    def ensure_sys_path(self):
        if self.base_dir not in sys.path:
            sys.path.insert(0, self.base_dir)

    def workspace_path(self, *parts: str) -> str:
        return os.path.join(self.workspace_dir, *parts)