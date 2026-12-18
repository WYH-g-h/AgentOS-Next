# core/native/sandbox.py
import re
import json
import os
import urllib.parse
from abc import ABC, abstractmethod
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
    "python", "python3", "py", "pip", "pip3", "playwright"
]

ALLOWED_DOMAINS = [
    "api.github.com", "api.weather.com", "api.openai.com",
    "restapi.amap.com", "api.tencentcloudapi.com",
]


class BaseSandbox(ABC):
    @abstractmethod
    def confine(self, tool_name: str, args: dict) -> str | None:
        pass

    @abstractmethod
    def format_output(self, tool_name: str, raw_result: str) -> str:
        pass


class LocalSandbox(BaseSandbox):
    def __init__(self):
        self.env_provider = get("system.env")
        self._api_credentials = self.env_provider.scan_credentials()
        self._policy_path = get("system.paths").sandbox_policy_file
        self._policy_mtime = -1
        self._extra_commands: list[str] = []
        self._extra_domains: list[str] = []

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
        """返回 None 代表放行，返回字符串代表拦截原因"""
        self._load_policy()

        # ================= 1. run_shell 拦截 =================
        if tool_name == "run_shell":
            command = (args.get("command") or "").strip()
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
                    return f"子命令（{base_cmd}）不在白名单中，拒绝执行。可编辑 memory/sandbox_policy.json 的 extra_allowed_commands 追加；或直接向用户说明无法执行。"

        # ================= 2. python_execute 拦截 =================
        elif tool_name == "python_execute":
            code = args.get("code", "")
            forbidden_keywords = [
                "os.system", "subprocess", "shutil.rmtree",
                "eval(", "exec(", "__import__", "ctypes",
                "importlib", "multiprocessing", "sys.setrecursionlimit",
                "getattr(", "globals(", "locals(", "os.popen"
            ]
            for kw in forbidden_keywords:
                if kw in code:
                    return f"检测到高危代码片段（{kw}），拒绝执行。请勿再尝试用其他方式绕过此类限制——若无法在沙箱内完成，请直接向用户说明原因。"

        # ================= 3. call_api 拦截 =================
        elif tool_name == "call_api":
            url = args.get("url", "")
            parsed = urllib.parse.urlparse(url)
            domain = (parsed.hostname or "").lower()

            if not domain:
                return "非法的 API URL。"
            if "localhost" in domain or "127.0.0.1" in domain or domain.startswith("192.168.") or domain.startswith("10."):
                return "禁止访问内网或本地 API。"
            if domain not in self._allowed_domains():
                return f"域名 {domain} 不在 API 白名单中。可编辑 memory/sandbox_policy.json 的 extra_allowed_domains 追加；或直接向用户说明无法访问。"

        # ================= 4. 文件操作拦截 =================
        elif tool_name in ["fs_read", "fs_write", "fs_append", "fs_list"]:
            filepath = args.get("filepath") or args.get("dir_path") or ""
            if ".." in filepath.replace("\\", "/").split("/"):
                return "禁止路径穿越（禁止使用 ../）。"

        return None

    def format_output(self, tool_name: str, raw_result: str) -> str:
        if not raw_result or not raw_result.strip():
            return f"✅ {tool_name} 执行成功（无输出）。"
        if raw_result.startswith("⚠️") or raw_result.startswith("❌") or raw_result.startswith("✅"):
            return raw_result
        return f"✅ {tool_name} 执行成功:\n{raw_result}"