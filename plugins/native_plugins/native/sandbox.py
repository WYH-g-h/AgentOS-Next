# plugins/native_plugins/native/sandbox.py
import re
import json
import os
import ast
import urllib.parse
from core.definitions.sandbox import SandboxProtocol
from core.registry import get
from core.logger import log

# 🌟 核心黑名单（无论前面写了什么，只要包含这些，直接毙）
DANGEROUS_PATTERNS = [
    r"rm\s+-rf", r"mkfs", r"dd\s+if=", r"del\s+/[fsq]",
    r"format\s+[a-zA-Z]:", r"shutdown", r"taskkill",
    r"reg\s+delete", r":\(\)\s*\{\s*:\|:&\s*\};:",
    r"drop\s+database", r"truncate\s+table"
]

# 🌟 默认白名单（不可被 sandbox_policy.json 移除，只能被追加）
ALLOWED_COMMANDS = [
    "dir", "ls", "start", "echo", "type", "cat", "mkdir", "copy", "move",
    "git", "npm", "node", "npx", "curl", "tar", "unzip", "findstr",
    "python", "python3", "py", "pip", "pip3", "playwright", "where"
]

ALLOWED_DOMAINS = [
    "api.github.com", "api.weather.com", "api.openai.com",
    "restapi.amap.com", "api.tencentcloudapi.com",
]

# 🌟 子命令级黑名单（即使命令在白名单里，这些子操作也拦）
SUBCOMMAND_DENY = {
    "git": ["push", "reset", "clean", "rebase", "filter-branch", "checkout"],
    "npm": ["publish", "unpublish"],
    "pip": ["uninstall"],
    "pip3": ["uninstall"],
    "curl": ["-x", "--request", "-d", "--data", "-f", "--form"],
}

# 🌟 python_execute AST 检查：禁止导入的模块（顶层包名）
_FORBIDDEN_MODULES = {
    "subprocess", "ctypes", "importlib", "multiprocessing",
    "shutil", "socket", "http", "urllib", "requests",
    "ftplib", "telnetlib", "smtplib", "pickle", "marshal",
}

# 🌟 python_execute AST 检查：禁止调用的函数全名
_FORBIDDEN_CALLS = {
    "eval", "exec", "__import__", "compile", "getattr", "setattr", "delattr",
    "globals", "locals", "vars", "input", "breakpoint",
    "os.system", "os.popen", "os.remove", "os.unlink", "os.rename",
    "os.rmdir", "os.chdir", "os.walk", "os.fork", "os.kill",
    "shutil.rmtree", "shutil.move", "shutil.copy", "shutil.copytree",
    "sys.setrecursionlimit", "sys.exit",
    "pathlib.Path.unlink", "pathlib.Path.rmdir",
}

# 🌟 python_execute AST 检查：禁止访问的属性（方法名）
_FORBIDDEN_ATTRS = {"unlink", "rmdir"}


def _resolve_call_name(func) -> str:
    """把 ast.Call.func 解析成点分全名，解析不了返回 ''。"""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        prefix = _resolve_call_name(func.value)
        return f"{prefix}.{func.attr}" if prefix else func.attr
    return ""


def _check_python_ast(code: str) -> str | None:
    """
    用 AST 检查 python_execute 代码。
    返回 None 放行；返回字符串为拦截原因。
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"代码语法错误: {e}"

    for node in ast.walk(tree):
        # 1. import 检查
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

        # 2. __builtins__ 访问
        elif isinstance(node, ast.Name) and node.id == "__builtins__":
            return "禁止访问 __builtins__"

        # 3. Call 检查
        elif isinstance(node, ast.Call):
            full_name = _resolve_call_name(node.func)
            if full_name in _FORBIDDEN_CALLS:
                return f"禁止调用: {full_name}()"

            if full_name == "open":
                # 放宽：允许动态路径（运行时由沙箱注入的 open 包装校验）
                # 仅静态拦截明显越界的字符串字面量
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    p = node.args[0].value.replace("\\", "/")
                    if p.startswith("/") or (len(p) >= 2 and p[1] == ":") or ".." in p.split("/"):
                        return f"禁止 open() 访问工作区以外路径: {node.args[0].value}"

        # 4. 危险属性访问（.unlink / .rmdir）
        elif isinstance(node, ast.Attribute) and node.attr in _FORBIDDEN_ATTRS:
            return f"禁止访问危险方法: .{node.attr}()"

    return None


# ==========================================
# 运行时 open 包装（注入到 python_execute 代码头部）
# ==========================================

_OPEN_GUARD_MARKER = "# __AGENT_OPEN_GUARD__"


def _build_open_guard(workspace_dir: str) -> str:
    """
    生成注入到 python_execute 代码头部的 open 包装。
    运行时校验路径：
      - 必须在 workspace 内
      - 禁止访问 .runtime 内部状态目录
    """
    return (
        f"{_OPEN_GUARD_MARKER}\n"
        "import builtins as _b, os as _os\n"
        "_real_open = _b.open\n"
        f"_WORKSPACE = _os.path.abspath({workspace_dir!r})\n"
        "def _safe_open(file, *a, **k):\n"
        "    if isinstance(file, int):\n"
        "        return _real_open(file, *a, **k)\n"
        "    p = _os.path.abspath(_os.path.join(_os.getcwd(), str(file)))\n"
        "    if not (p == _WORKSPACE or p.startswith(_WORKSPACE + _os.sep)):\n"
        "        raise PermissionError(f'禁止访问工作区以外路径: {file}')\n"
        "    if (_os.sep + '.runtime') in p:\n"
        "        raise PermissionError('禁止访问 .runtime 内部状态目录')\n"
        "    return _real_open(p, *a, **k)\n"
        "_b.open = _safe_open\n"
    )


class LocalSandbox(SandboxProtocol):
    def __init__(self):
        self.env_provider = get("system.env")
        self._api_credentials = self.env_provider.scan_credentials()
        self._policy_path = get("system.paths").sandbox_policy_file
        self._policy_mtime = -1
        self._extra_commands: list[str] = []
        self._extra_domains: list[str] = []
        self._workspace_dir = get("system.paths").workspace_dir

    def _load_policy(self):
        """读 memory/sandbox_policy.json（mtime 缓存）。文件只能追加白名单，不能删默认项。"""
        if not os.path.exists(self._policy_path):
            self._extra_commands = []
            self._extra_domains = []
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
            self._policy_mtime = mtime
            log.info(f"  -> 🛡️ [沙箱] 已加载策略扩展: +{len(self._extra_commands)} 命令, +{len(self._extra_domains)} 域名")
        except Exception as e:
            log.error(f"  -> ⚠️ [沙箱] 读取 sandbox_policy.json 失败，回退默认白名单: {e}")
            self._extra_commands = []
            self._extra_domains = []

    def _allowed_commands(self) -> list[str]:
        return ALLOWED_COMMANDS + self._extra_commands

    def _allowed_domains(self) -> list[str]:
        return ALLOWED_DOMAINS + self._extra_domains

    def inject_credentials(self, domain: str, headers: dict) -> dict:
        if domain in self._api_credentials:
            headers.update(self._api_credentials[domain])
            log.info(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")
        return headers

    def confine(self, tool_name: str, args: dict) -> str | None:
        """返回 None 代表放行，返回字符串代表拦截原因。
        注：python_execute 放行时会原地修改 args["code"]（注入 open 运行时包装）。"""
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

                # 子命令级黑名单：命令在白名单，但子操作危险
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

            # 放行前注入运行时 open 包装（防动态路径逃逸 + 拦 .runtime）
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
            if method in ("POST", "PUT", "PATCH", "DELETE"):
                return f"沙箱默认只允许 GET 请求，{method} 属于写操作，拒绝执行。"

        # ================= 4. 文件操作拦截 =================
        elif tool_name in ["fs_read", "fs_write", "fs_append", "fs_list"]:
            filepath = args.get("filepath") or args.get("dir_path") or ""
            if ".." in filepath.replace("\\", "/").split("/"):
                return "禁止路径穿越（禁止使用 ../）。"
            norm = filepath.replace("\\", "/").strip("/")
            if norm == ".runtime" or norm.startswith(".runtime/"):
                return "禁止访问系统运行时目录（.runtime）。"

        return None