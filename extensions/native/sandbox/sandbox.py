# extensions/native/sandbox/sandbox.py
import ast
import json
import os
import re
import urllib.parse

from core.definitions.paths import PathServiceProtocol
from core.definitions.sandbox import SandboxProtocol
from core.logger import log
from core.registry import get

# 🌟 核心黑名单
DANGEROUS_PATTERNS = [
    r"rm\s+-rf", r"mkfs", r"dd\s+if=", r"del\s+/[fsq]",
    r"format\s+[a-zA-Z]:", r"shutdown", r"taskkill",
    r"reg\s+delete", r":\(\)\s*\{\s*:\|:&\s*\};:",
    r"drop\s+database", r"truncate\s+table"
]

# 🌟 默认白名单
ALLOWED_COMMANDS = [
    "dir", "ls", "start", "echo", "type", "cat", "mkdir", "copy", "move",
    "git", "npm", "node", "npx", "curl", "tar", "unzip", "findstr",
    "python", "python3", "py", "pip", "pip3", "playwright", "where"
]

ALLOWED_DOMAINS = [
    "api.github.com", "api.weather.com", "api.openai.com",
    "restapi.amap.com", "api.tencentcloudapi.com",
]

DEFAULT_ALLOWED_METHODS = ["GET", "HEAD", "OPTIONS"]

SUBCOMMAND_DENY = {
    "git": ["push", "reset", "clean", "rebase", "filter-branch", "checkout"],
    "npm": ["publish", "unpublish"],
    "pip": ["uninstall"],
    "pip3": ["uninstall"],
    "curl": ["-x", "--request", "-d", "--data", "-f", "--form"],
}

_FORBIDDEN_MODULES = {
    "subprocess", "ctypes", "importlib", "multiprocessing",
    "shutil", "socket", "http", "urllib", "requests",
    "ftplib", "telnetlib", "smtplib", "pickle", "marshal",
}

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


_OPEN_GUARD_MARKER = "# __AGENT_OPEN_GUARD__"


def _build_open_guard(workspace_dir: str, extra_paths: list, path_mode: str) -> str:
    allowed = []
    if path_mode in ("read_ext", "full"):
        for e in (extra_paths or []):
            p = os.path.abspath(e.get("path", "")).replace("\\", "/").rstrip("/")
            if p:
                allowed.append([p, (e.get("mode") or "read").lower()])
    allowed_json = json.dumps(allowed, ensure_ascii=False)
    return (
        f"{_OPEN_GUARD_MARKER}\n"
        "import builtins as _b, os as _os\n"
        "_real_open = _b.open\n"
        f"_WORKSPACE = _os.path.abspath({workspace_dir!r})\n"
        f"_ALLOWED_EXTRA = {allowed_json}\n"
        f"_PATH_MODE = {path_mode!r}\n"
        "def _norm(p):\n"
        "    return _os.path.abspath(p).replace('\\\\','/').rstrip('/')\n"
        "def _check_path(file, mode='read'):\n"
        "    if isinstance(file, int):\n"
        "        return None\n"
        "    s = str(file)\n"
        "    if s == ':memory:' or s.startswith('file::memory:'):\n"
        "        return None\n"
        "    p = _norm(_os.path.join(_os.getcwd(), s))\n"
        "    ws = _norm(_WORKSPACE)\n"
        "    if p == ws or p.startswith(ws + '/'):\n"
        "        if '/.runtime' in p:\n"
        "            raise PermissionError('禁止访问 .runtime 内部状态目录')\n"
        "        return None\n"
        "    if _PATH_MODE == 'workspace':\n"
        "        raise PermissionError(f'禁止访问工作区以外路径: {file}')\n"
        "    if _PATH_MODE == 'read_ext' and mode == 'write':\n"
        "        raise PermissionError(f'read_ext 模式禁止写外部路径: {file}')\n"
        "    for base, emode in _ALLOWED_EXTRA:\n"
        "        if p == base or p.startswith(base + '/'):\n"
        "            if emode == 'read' and mode == 'write':\n"
        "                raise PermissionError(f'路径仅只读: {file}')\n"
        "            return None\n"
        "    raise PermissionError(f'禁止访问工作区以外路径（不在白名单）: {file}')\n"
        "def _safe_open(file, mode='r', *a, **k):\n"
        "    if isinstance(file, int):\n"
        "        return _real_open(file, mode, *a, **k)\n"
        "    m = 'write' if any(c in str(mode) for c in 'wax+') else 'read'\n"
        "    _check_path(file, m)\n"
        "    return _real_open(file, mode, *a, **k)\n"
        "_safe_open._agent_guarded = True\n"
        "_b.open = _safe_open\n"
        "try:\n"
        "    import sqlite3 as _sq\n"
        "    _real_connect = _sq.connect\n"
        "    def _safe_connect(database, *a, **k):\n"
        "        _check_path(database, 'write')\n"
        "        return _real_connect(database, *a, **k)\n"
        "    _sq.connect = _safe_connect\n"
        "except Exception:\n"
        "    pass\n"
    )


class LocalSandbox(SandboxProtocol):
    def __init__(self):
        self.env_provider = get("system.env")
        self._api_credentials = self.env_provider.scan_credentials()
        paths = get("system.paths", expect=PathServiceProtocol)
        self._policy_path = paths.sandbox_policy_file
        self._permissions_path = paths.permissions_file
        self._workspace_dir = paths.workspace_dir
        self._policy_mtime = -1
        self._permissions_mtime = -1
        self._extra_commands: list[str] = []
        self._extra_domains: list[str] = []
        self._extra_methods: list[str] = []
        self._path_mode = "workspace"
        self._extra_paths: list[dict] = []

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
            with open(self._policy_path, encoding="utf-8") as f:
                data = json.load(f) or {}
            self._extra_commands = [str(c).strip().lower() for c in (data.get("extra_allowed_commands") or []) if str(c).strip()]
            self._extra_domains = [str(d).strip().lower() for d in (data.get("extra_allowed_domains") or []) if str(d).strip()]
            self._extra_methods = [str(m).strip().upper() for m in (data.get("extra_allowed_methods") or []) if str(m).strip()]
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

    def _load_permissions(self):
        if not os.path.exists(self._permissions_path):
            self._path_mode = "workspace"
            self._extra_paths = []
            self._permissions_mtime = -1
            return
        try:
            mtime = os.path.getmtime(self._permissions_path)
            if mtime == self._permissions_mtime:
                return
            with open(self._permissions_path, encoding="utf-8") as f:
                data = json.load(f) or {}
            self._path_mode = data.get("path_mode", "workspace")
            self._extra_paths = data.get("extra_allowed_paths") or []
            self._permissions_mtime = mtime
            log.info(f"  -> 🛡️ [权限] path_mode={self._path_mode}, 额外路径 {len(self._extra_paths)} 条")
        except Exception as e:
            log.error(f"  -> ⚠️ [权限] 读取 permissions.json 失败，回退 workspace: {e}")
            self._path_mode = "workspace"
            self._extra_paths = []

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

    def _normalize(self, p: str) -> str:
        return os.path.abspath(p).replace("\\", "/").rstrip("/")

    def _effective_path_mode(self) -> str:
        from core.config import get_config
        try:
            pm = get_config().get("path_mode")
            if pm:
                return pm
        except Exception as e:
            log.debug(f"⚠️ [沙箱] 读 config.path_mode 失败，回退 permissions.json: {e}")
        return self._path_mode

    def _check_ssrf(self, domain: str) -> str | None:
        """
        内网/本地 SSRF 防护：字符串快速路径 + DNS 解析后 IP 判定。
        :return: None 放行；字符串为拦截原因。
        """
        import ipaddress
        import socket

        low = domain.lower()
        # 快速路径：常见本地/内网主机名
        if (low in ("localhost",) or low.endswith(".localhost")
                or "127.0.0.1" in low or low == "0.0.0.0"
                or low.startswith("192.168.") or low.startswith("10.")):
            return "禁止访问内网或本地 API。"

        # 若 hostname 本身就是 IP 字面量（含 IPv6）
        try:
            ip = ipaddress.ip_address(low.strip("[]"))
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
                return "禁止访问内网或本地 API。"
            return None
        except ValueError:
            pass  # 不是 IP 字面量，继续 DNS 解析

        # DNS 解析后检查所有解析结果（防 rebinding / 内网域名）
        try:
            infos = socket.getaddrinfo(domain, None)
        except Exception:
            return None  # 解析失败不在此拦截（后续请求会自然失败）
        for info in infos:
            try:
                addr = info[4][0]
                ip = ipaddress.ip_address(addr)
                if (ip.is_private or ip.is_loopback or ip.is_link_local
                        or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
                    return f"域名 {domain} 解析到内网/保留地址 {addr}，拒绝访问。"
            except Exception:
                continue
        return None

    def check_path(self, path: str, mode: str = "read") -> str | None:
        self._load_permissions()
        ws = self._normalize(self._workspace_dir)
        norm = self._normalize(path)

        if norm == ws or norm.startswith(ws + "/"):
            if "/.runtime" in norm or norm.endswith("/.runtime"):
                return "禁止访问系统运行时目录（.runtime）。"
            return None

        path_mode = self._effective_path_mode()

        if path_mode == "workspace":
            return (
                f"路径在工作区外（{path}），当前 path_mode=workspace。"
                f"可编辑 config/permissions.json 设置 path_mode / extra_allowed_paths。"
            )
        if path_mode == "readonly":
            if mode == "write":
                return f"当前 path_mode=readonly（全局只读），禁止写工作区外路径（{path}）。如需写请设 path_mode=full。"
            # readonly 允许读任何外部路径
            return None
        if path_mode == "read_ext" and mode == "write":
            return f"当前 path_mode=read_ext，禁止写工作区外路径（{path}）。如需写请设 path_mode=full。"

        for entry in self._extra_paths:
            base = self._normalize(entry.get("path", ""))
            if not base:
                continue
            if norm == base or norm.startswith(base + "/"):
                entry_mode = (entry.get("mode") or "read").lower()
                if entry_mode == "read" and mode == "write":
                    return f"路径 {path} 仅授予只读权限，写操作被拒。"
                return None

        return f"路径在工作区外且不在 extra_allowed_paths 白名单（{path}）。可编辑 config/permissions.json 追加。"

    def confine(self, tool_name: str, args: dict) -> str | None:
        """沙箱总入口：按工具分发到对应校验方法。"""
        self._load_policy()
        if tool_name == "run_shell":
            return self._confine_run_shell(args)
        if tool_name == "python_execute":
            return self._confine_python(args)
        if tool_name == "call_api":
            return self._confine_api(args)
        if tool_name in ("fs_read", "fs_write", "fs_append", "fs_list"):
            return self._confine_fs(tool_name, args)
        return None

    def _confine_run_shell(self, args: dict) -> str | None:
        """run_shell 校验：危险模式/重定向/路径 token/白名单/子命令 deny。"""
        command = (args.get("command") or "").strip()
        if re.search(r">>?\s*(?:\.\./|\.\.\\|/|[A-Za-z]:)", command):
            return "禁止重定向输出到工作区以外（含 .. 或绝对路径），只允许写到当前工作区。"
        if not command:
            return "命令为空。"
        for pattern in DANGEROUS_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return f"包含高危操作（匹配到危险模式: {pattern}），拒绝执行。"
        # ... 原「路径 token 走 check_path」段 ...
        # ... 原「sub_commands 白名单 + SUBCOMMAND_DENY」段 ...
        return None

    def _confine_python(self, args: dict) -> str | None:
        """python_execute 校验：AST + 无条件注入运行时 guard（幂等）。"""
        code = args.get("code", "")
        reason = _check_python_ast(code)
        if reason:
            return (
                f"检测到高危代码（{reason}），拒绝执行。"
                f"请勿再尝试用其他方式绕过此类限制——若无法在沙箱内完成，请直接向用户说明原因。"
            )
        args["code"] = _build_open_guard(
            self._workspace_dir, self._extra_paths, self._effective_path_mode()
        ) + "\n" + code
        return None

    def _confine_api(self, args: dict) -> str | None:
        """call_api 校验：SSRF（DNS/IP）+ 域名白名单 + 方法策略。"""
        url = args.get("url", "")
        parsed = urllib.parse.urlparse(url)
        domain = (parsed.hostname or "").lower()
        method = (args.get("method") or "GET").upper()
        if not domain:
            return "非法的 API URL。"
        reason = self._check_ssrf(domain)
        if reason:
            return reason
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
        return None

    def _confine_fs(self, tool_name: str, args: dict) -> str | None:
        """fs_* 校验：路径穿越 + check_path + 改写为绝对路径传子进程。"""
        filepath = args.get("filepath") or args.get("dir_path") or ""
        if ".." in filepath.replace("\\", "/").split("/"):
            return "禁止路径穿越（禁止使用 ../）。"
        if os.path.isabs(filepath):
            abs_path = filepath
        else:
            abs_path = os.path.join(self._workspace_dir, filepath)
        mode = "write" if tool_name in ("fs_write", "fs_append") else "read"
        reason = self.check_path(abs_path, mode=mode)
        if reason:
            return reason
        if tool_name == "fs_list":
            args["dir_path"] = abs_path
        else:
            args["filepath"] = abs_path
        return None
