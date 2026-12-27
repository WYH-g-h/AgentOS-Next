# extensions/native/system/paths.py
import os
import sys

_ANCHORS = ("requirements.txt", "README.md", ".git", "streamlit_app.py")


def _is_frozen() -> bool:
    """PyInstaller / Nuitka 等打包后的运行态。"""
    return getattr(sys, "frozen", False)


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


def _frozen_base_dir() -> str:
    """打包运行态的项目根：优先 sys._MEIPASS（PyInstaller），否则 exe 所在目录。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return os.path.abspath(meipass)
    return os.path.dirname(os.path.abspath(sys.executable))


class PathService:
    def __init__(self, base_dir: str | None = None, workspace_dir: str | None = None):
        # ---- base_dir ----
        if base_dir is None:
            base_dir = os.environ.get("AGENT_BASE_DIR")
        if base_dir is None:
            if _is_frozen():
                base_dir = _frozen_base_dir()
            else:
                base_dir = _find_base_dir(os.path.dirname(os.path.abspath(__file__)))
        self.base_dir = os.path.abspath(base_dir)

        # ---- workspace_dir ----
        if workspace_dir is None:
            # frozen 模式默认用 exe 同级 workspace（不写进 _MEIPASS 临时目录）
            if _is_frozen() and not os.environ.get("AGENT_WORKSPACE_DIR"):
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
        self.mcp_server_script = os.path.join(self.toolchain_dir, "mcp_server.py")  # 或 "server.py"
        self.tokenizer_file = os.path.join(self.assets_dir, "cl100k_base.tiktoken")
        self.config_dir = os.path.join(self.base_dir, "config")
        self.permissions_file = os.path.join(self.config_dir, "permissions.json")
        self.profiles_file = os.path.join(self.config_dir, "profiles.json")

    def ensure_sys_path(self):
        if self.base_dir not in sys.path:
            sys.path.insert(0, self.base_dir)

    def workspace_path(self, *parts: str) -> str:
        return os.path.join(self.workspace_dir, *parts)
