# plugins/native_plugins/native/sandbox.py
import re
import json
import os
import ast
import urllib.parse
from core.definitions.sandbox import SandboxProtocol
from core.registry import get
from core.logger import log
from core.definitions.paths import PathServiceProtocol

# 🌟 核心黑名单
DANGEROUS_PATTERNS = [
    r"rm\s+-rf", r"mkfs", r"dd\s+if=", r"del\s+/[fsq]",
    r"format\s+[a-zA-Z]:", r"shutdown", r"taskkill",
    r"reg\s+delete", r":\(\)\s*\{\s*:\|:&\s*\};:",
    r"drop\s+database", r"truncate\s+table"
]

# 🌟 默认白名单（不可被 sandbox_policy.json 移除，只能追加）
ALLOWED_COMMANDS = [
    "dir", "ls", "start", "echo", "type", "cat", "mkdir", "copy", "move",
    "git", "npm", "node", "npx", "curl", "tar", "unzip", "findstr",
    "python", "python3", "py", "pip", "pip3", "playwright", "where"
]

ALLOWED_DOMAINS = [
    "api.github.com", "api.weather.com", "api.openai.com",
    "restapi.amap.com", "api.tencentcloudapi.com",
]

# 🌟 默认允许的 HTTP 方法（可被 extra_allowed_methods 追加）
DEFAULT_ALLOWED_METHODS = ["GET", "HEAD", "OPTIONS"]

# 🌟 子命令级黑名单
SUBCOMMAND_DENY = {
    "git": ["push", "reset", "clean", "rebase", "filter-branch", "checkout"],
    "npm": ["publish", "unpublish"],
    "pip": ["uninstall"],
    "pip3": ["uninstall"],
    "curl": ["-x", "--request", "-d", "--data", "-f", "--form"],
}

# 🌟 python_execute AST 检查：禁止导入的模块
_FORBIDDEN_MODULES = {
    "subprocess", "ctypes", "importlib", "multiprocessing",
    "shutil", "socket", "http", "urllib", "requests",
    "ftplib", "telnetlib", "smtplib", "pickle", "marshal",
}

# 🌟 python_execute AST 检查：禁止调用的函数全名
# 注意：os.walk 已移除（合理遍历工作区需要它，越界由运行时 open 包装拦）
_FORBIDDEN_CALLS = {
    "eval", "exec", "__import__", "compile", "getattr", "setattr", "delattr",
    "globals", "locals", "vars", "input", "breakpoint",
    "os.system", "os.popen", "os.remove", "os.unlink", "os.rename",
    "os.rmdir", "os.chdir", "os.fork", "os.kill",
    "shutil.rmtree", "shutil.move", "shutil.copy", "shutil.copytree",
    "sys.setrecursionlimit", "sys.exit",
    "pathlib.Path.unlink", "pathlib.Path.rmdir",
}

_FORBIDDEN_ATTRS = {"unlink", "rmdir"}


def _resolve_call_name(func) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        prefix = _resolve_call_name(func.value)
        return f"{prefix}.{func.attr}" if prefix else func.attr
    return ""


def _check_python_ast(code: str) -> str | None:
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"代码语法错误: {e}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in _FORBIDDEN_MODULES:
                    return f"禁止导入模块: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                top = node.module.split(".")[0]
                if top in _FORBIDDEN_MODULES:
                    return f"禁止导入模块: {node.module}"

        elif isinstance(node, ast.Name) and node.id == "__builtins__":
            return "禁止访问 __builtins__"

        elif isinstance(node, ast.Call):
            full_name = _resolve_call_name(node.func)
            if full_name in _FORBIDDEN_CALLS:
                return f"禁止调用: {full_name}()"

            if full_name == "open":
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    p = node.args[0].value.replace("\\", "/")
                    if p.startswith("/") or (len(p) >= 2 and p[1] == ":") or ".." in p.split("/"):
                        return f"禁止 open() 访问工作区以外路径: {node.args[0].value}"

        elif isinstance(node, ast.Attribute) and node.attr in _FORBIDDEN_ATTRS:
            return f"禁止访问危险方法: .{node.attr}()"

    return None


# ==========================================
# 运行时 open + sqlite3 包装（注入到 python_execute 代码头部）
# ==========================================

_OPEN_GUARD_MARKER = "# __AGENT_OPEN_GUARD__"


def _build_open_guard(workspace_dir: str) -> str:
    """
    注入 python_execute 代码头部：
      1. 包装 builtins.open：路径必须在 workspace 内，禁 .runtime
      2. 包装 sqlite3.connect：同样校验路径（防 C 层绕过 open guard）
    """
    return (
        f"{_OPEN_GUARD_MARKER}\n"
        "import builtins as _b, os as _os\n"
        "_real_open = _b.open\n"
        f"_WORKSPACE = _os.path.abspath({workspace_dir!r})\n"
        "def _check_path(file):\n"
        "    if isinstance(file, int):\n"
        "        return None\n"
        "    s = str(file)\n"
        "    if s == ':memory:' or s.startswith('file::memory:'):\n"
        "        return None\n"
        "    p = _os.path.abspath(_os.path.join(_os.getcwd(), s))\n"
        "    if not (p == _WORKSPACE or p.startswith(_WORKSPACE + _os.sep)):\n"
        "        raise PermissionError(f'禁止访问工作区以外路径: {file}')\n"
        "    if (_os.sep + '.runtime') in p:\n"
        "        raise PermissionError('禁止访问 .runtime 内部状态目录')\n"
        "    return p\n"
        "def _safe_open(file, *a, **k):\n"
        "    if isinstance(file, int):\n"
        "        return _real_open(file, *a, **k)\n"
        "    p = _check_path(file)\n"
        "    return _real_open(p, *a, **k)\n"
        "_b.open = _safe_open\n"
        "try:\n"
        "    import sqlite3 as _sq\n"
        "    _real_connect = _sq.connect\n"
        "    def _safe_connect(database, *a, **k):\n"
        "        _check_path(database)\n"
        "        return _real_connect(database, *a, **k)\n"
        "    _sq.connect = _safe_connect\n"
        "except Exception:\n"
        "    pass\n"
    )


class LocalSandbox(SandboxProtocol):
    def __init__(self):
        self.env_provider = get("system.env")
        self._api_credentials = self.env_provider.scan_credentials()
        self._policy_path = get("system.paths").sandbox_policy_file
        self._policy_mtime = -1
        self._extra_commands: list[str] = []
        self._extra_domains: list[str] = []
        self._extra_methods: list[str] = []
        self._workspace_dir = get("system.paths", expect=PathServiceProtocol).workspace_dir

    def _load_policy(self):
        if not os.path.exists(self._policy_path):
            self._extra_commands = []
            self._extra_domains = []
            self._extra_methods = []
            self._policy_mtime = -1
            return
        try:
            mtime = os.path.getmtime(self._policy_path)
            if mtime == self._policy_mtime:
                return
            with open(self._policy_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._extra_commands = [
                str(c).strip().lower()
                for c in (data.get("extra_allowed_commands") or [])
                if str(c).strip()
            ]
            self._extra_domains = [
                str(d).strip().lower()
                for d in (data.get("extra_allowed_domains") or [])
                if str(d).strip()
            ]
            self._extra_methods = [
                str(m).strip().upper()
                for m in (data.get("extra_allowed_methods") or [])
                if str(m).strip()
            ]
            self._policy_mtime = mtime
            log.info(
                f"  -> 🛡️ [沙箱] 已加载策略扩展: +{len(self._extra_commands)} 命令, "
                f"+{len(self._extra_domains)} 域名, +{len(self._extra_methods)} 方法"
            )
        except Exception as e:
            log.error(f"  -> ⚠️ [沙箱] 读取 sandbox_policy.json 失败，回退默认: {e}")
            self._extra_commands = []
            self._extra_domains = []
            self._extra_methods = []

    def _allowed_commands(self) -> list[str]:
        return ALLOWED_COMMANDS + self._extra_commands

    def _allowed_domains(self) -> list[str]:
        return ALLOWED_DOMAINS + self._extra_domains

    def _allowed_methods(self) -> list[str]:
        return DEFAULT_ALLOWED_METHODS + self._extra_methods

    def inject_credentials(self, domain: str, headers: dict) -> dict:
        if domain in self._api_credentials:
            headers.update(self._api_credentials[domain])
            log.info(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")
        return headers

    def confine(self, tool_name: str, args: dict) -> str | None:
        self._load_policy()

        # ================= 1. run_shell 拦截 =================
        if tool_name == "run_shell":
            command = (args.get("command") or "").strip()
            if re.search(r">>?\s*(?:\.\./|\.\.\\|/|[A-Za-z]:)", command):
                return "禁止重定向输出到工作区以外（含 .. 或绝对路径），只允许写到当前工作区。"

            if not command:
                return "命令为空。"

            for pattern in DANGEROUS_PATTERNS:
                if re.search(pattern, command, re.IGNORECASE):
                    return f"包含高危操作（匹配到危险模式: {pattern}），拒绝执行。"

            sub_commands = re.split(r"&&|\|\||[;|]", command)
            allowed_cmds = self._allowed_commands()

            for sub_cmd in sub_commands:
                sub_cmd = sub_cmd.strip()
                if not sub_cmd:
                    continue

                parts = sub_cmd.split()
                base_cmd = parts[0].lower()
                base_cmd = base_cmd.replace("\\", "/").split("/")[-1]

                if base_cmd in [">", "<", "2>", ">nul"]:
                    continue

                if base_cmd in ["python", "python3", "py"]:
                    if "-c" in parts:
                        return "禁止使用 run_shell 执行 python -c，请调用 python_execute。若 python_execute 也被拦，请直接向用户说明沙箱限制，不要反复换写法重试。"
                    if "-m" not in parts:
                        return "禁止使用 run_shell 执行任意 Python 脚本，请调用 python_execute。若 python_execute 也被拦，请直接向用户说明沙箱限制，不要反复换写法重试。"

                if base_cmd not in allowed_cmds:
                    return (
                        f"子命令（{base_cmd}）不在白名单中，拒绝执行。"
                        f"当前允许的命令: {', '.join(allowed_cmds)}。"
                        f"可编辑 memory/sandbox_policy.json 的 extra_allowed_commands 追加；"
                        f"或直接向用户说明无法执行。"
                    )

                if base_cmd in SUBCOMMAND_DENY:
                    rest_tokens = [p.lower() for p in parts[1:]]
                    for deny in SUBCOMMAND_DENY[base_cmd]:
                        if deny.startswith("-"):
                            if deny in rest_tokens:
                                return f"子命令（{base_cmd} {deny}）属于高风险写操作，拒绝执行。"
                        else:
                            if deny in rest_tokens:
                                return f"子命令（{base_cmd} {deny}）属于高风险操作，拒绝执行。"

        # ================= 2. python_execute 拦截 =================
        elif tool_name == "python_execute":
            code = args.get("code", "")
            reason = _check_python_ast(code)
            if reason:
                return (
                    f"检测到高危代码（{reason}），拒绝执行。"
                    f"请勿再尝试用其他方式绕过此类限制——若无法在沙箱内完成，请直接向用户说明原因。"
                )

            if _OPEN_GUARD_MARKER not in code:
                args["code"] = _build_open_guard(self._workspace_dir) + "\n" + code

        # ================= 3. call_api 拦截 =================
        elif tool_name == "call_api":
            url = args.get("url", "")
            parsed = urllib.parse.urlparse(url)
            domain = (parsed.hostname or "").lower()
            method = (args.get("method") or "GET").upper()

            if not domain:
                return "非法的 API URL。"
            if "localhost" in domain or "127.0.0.1" in domain or domain.startswith("192.168.") or domain.startswith("10."):
                return "禁止访问内网或本地 API。"
            if domain not in self._allowed_domains():
                return (
                    f"域名 {domain} 不在 API 白名单中。"
                    f"当前允许的域名: {', '.join(self._allowed_domains())}。"
                    f"可编辑 memory/sandbox_policy.json 的 extra_allowed_domains 追加；"
                    f"或直接向用户说明无法访问。"
                )
            allowed_methods = self._allowed_methods()
            if method not in allowed_methods:
                return (
                    f"HTTP 方法 {method} 未解锁。当前允许: {', '.join(allowed_methods)}。"
                    f"可编辑 memory/sandbox_policy.json 的 extra_allowed_methods 追加（如 [\"POST\"]）；"
                    f"或直接向用户说明需要授权。"
                )

        # ================= 4. 文件操作拦截 =================
        elif tool_name in ["fs_read", "fs_write", "fs_append", "fs_list"]:
            filepath = args.get("filepath") or args.get("dir_path") or ""
            if ".." in filepath.replace("\\", "/").split("/"):
                return "禁止路径穿越（禁止使用 ../）。"
            norm = filepath.replace("\\", "/").strip("/")
            if norm == ".runtime" or norm.startswith(".runtime/"):
                return "禁止访问系统运行时目录（.runtime）。"

        return None