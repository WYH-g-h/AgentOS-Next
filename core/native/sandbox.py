# core/native/sandbox.py
import re
import urllib.parse
from abc import ABC, abstractmethod
from core.registry import get
from core.logger import log

DANGEROUS_PATTERNS = [
    r"rm\s+-rf", r"mkfs", r"dd\s+if=", r"del\s+/[fsq]",
    r"format\s+[a-zA-Z]:", r"shutdown", r"taskkill",
    r"reg\s+delete", r":\(\)\s*\{\s*:\|:&\s*\};:",
]
ALLOWED_COMMANDS = [
    "dir", "ls", "start", "echo", "type",
    "cat", "mkdir", "copy", "move",
    "git", "npm", "node", "curl", "tar", "unzip", "findstr"
]
ALLOWED_DOMAINS = [
    "api.github.com", "api.weather.com", "api.openai.com",
    "restapi.amap.com", "api.tencentcloudapi.com",
]


class BaseSandbox(ABC):
    @abstractmethod
    def confine(self, tool_name: str, args: dict) -> str | None:
        """沙箱判定：放行返回 None；拦截返回拦截原因(str)"""
        pass

    @abstractmethod
    def format_output(self, tool_name: str, raw_result: str) -> str:
        """统一格式化工具输出结果"""
        pass


class LocalSandbox(BaseSandbox):
    def __init__(self):
        self.env_provider = get("system.env")
        self._api_credentials = self.env_provider.scan_credentials()

    def inject_credentials(self, domain: str, headers: dict) -> dict:
        if domain in self._api_credentials:
            headers.update(self._api_credentials[domain])
            log.info(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")
        return headers

    def confine(self, tool_name: str, args: dict) -> str | None:
        """返回 None 代表放行，返回字符串代表拦截原因"""
        # 1. run_shell 拦截
        if tool_name == "run_shell":
            command = (args.get("command") or "").strip()
            if not command:
                return "命令为空。"

            # 拦截一切命令拼接与管道
            if re.search(r"[&|;><`]", command):
                return "包含被禁止的管道或重定向操作符（&, |, ;, >, <, `），拒绝执行。"

            base_cmd = command.split()[0].lower()
            if base_cmd in ["python", "python3", "py", "pip", "pip3"]:
                return "请勿使用 run_shell 执行 Python 命令。请调用 python_execute。"

            for pattern in DANGEROUS_PATTERNS:
                if re.search(pattern, command, re.IGNORECASE):
                    return f"包含高危操作（{pattern}），拒绝执行。"

            if base_cmd not in ALLOWED_COMMANDS:
                return f"命令（{base_cmd}）不在白名单中，拒绝执行。"

        # 2. python_execute 拦截
        elif tool_name == "python_execute":
            code = args.get("code", "")
            # 危险反射和逃逸特征
            forbidden_keywords = [
                "os.system", "subprocess", "shutil.rmtree",
                "eval(", "exec(", "__import__", "ctypes",
                "importlib", "multiprocessing", "sys.setrecursionlimit",
                "getattr(", "globals(", "locals(", "os.popen"
            ]
            for kw in forbidden_keywords:
                if kw in code:
                    return f"检测到高危代码片段（{kw}），拒绝执行。"

        # 3. call_api 拦截
        elif tool_name == "call_api":
            url = args.get("url", "")
            parsed = urllib.parse.urlparse(url)
            domain = parsed.hostname  # 使用 hostname 而不是 netloc，剥离 user@host 伪装

            if not domain:
                return "非法的 API URL。"
            if "localhost" in domain or "127.0.0.1" in domain or domain.startswith("192.168."):
                return "禁止访问内网或本地 API。"
            if domain not in ALLOWED_DOMAINS:
                return f"域名 {domain} 不在 API 白名单中。"

        # 4. 文件路径穿越拦截
        elif tool_name in ["fs_read", "fs_write", "fs_append", "fs_list"]:
            filepath = args.get("filepath") or args.get("dir_path") or ""
            if ".." in filepath.replace("\\", "/").split("/"):
                return "禁止路径穿越（禁止使用 ../）。"

        return None

    def format_output(self, tool_name: str, raw_result: str) -> str:
        """执行后置拦截：统一包装输出结果"""
        if not raw_result or not raw_result.strip():
            return f"✅ {tool_name} 执行成功（无输出）。"

        # 如果工具内部已经抛出了错误标识，透传即可
        if raw_result.startswith("⚠️") or raw_result.startswith("❌") or raw_result.startswith("✅"):
            return raw_result

        return f"✅ {tool_name} 执行成功:\n{raw_result}"