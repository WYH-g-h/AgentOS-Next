# core/native/sandbox.py
import re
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

# 🌟 扩充后的白名单（支持 python/npx/pip 等现代工具）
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

    def inject_credentials(self, domain: str, headers: dict) -> dict:
        if domain in self._api_credentials:
            headers.update(self._api_credentials[domain])
            log.info(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")
        return headers

    def confine(self, tool_name: str, args: dict) -> str | None:
        """返回 None 代表放行，返回字符串代表拦截原因"""

        # ================= 1. run_shell 拦截 =================
        if tool_name == "run_shell":
            command = (args.get("command") or "").strip()
            if not command:
                return "命令为空。"

            # 第一道防线：全局黑名单匹配（一票否决）
            for pattern in DANGEROUS_PATTERNS:
                if re.search(pattern, command, re.IGNORECASE):
                    return f"包含高危操作（匹配到危险模式: {pattern}），拒绝执行。"

            # 第二道防线：拆分命令，逐段验证白名单
            # 兼容 Windows 和 Linux 的管道与连接符：&&, ||, ;, |
            sub_commands = re.split(r"&&|\|\||[;|]", command)

            for sub_cmd in sub_commands:
                sub_cmd = sub_cmd.strip()
                if not sub_cmd:
                    continue

                # 提取子命令的开头单词
                parts = sub_cmd.split()
                base_cmd = parts[0].lower()

                # 去除可能的路径前缀 (比如 C:\Windows\system32\cmd.exe -> cmd.exe)
                base_cmd = base_cmd.replace("\\", "/").split("/")[-1]

                # 过滤掉纯重定向符号导致解析出的空壳
                if base_cmd in [">", "<", "2>", ">nul"]:
                    continue

                # 处理 python -c "..." 这种被切分后引号丢失的情况
                # 实际上 re.split 不管引号，所以这里可能会把 python -c "print(1)" 切开
                # 为了安全，如果是带有引号的代码，在 run_shell 里通常是被禁止的（应该走 python_execute）
                if base_cmd in ["python", "python3", "py"]:
                    if "-c" in parts or "-m" in parts:
                        # 允许 python -m 工具名 (比如 python -m playwright)
                        pass
                    else:
                        return "禁止使用 run_shell 执行任意 Python 代码，请调用 python_execute。"

                # 判断子命令是否在白名单中
                if base_cmd not in ALLOWED_COMMANDS:
                    return f"子命令（{base_cmd}）不在白名单中，拒绝执行。"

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
                    return f"检测到高危代码片段（{kw}），拒绝执行。"

        # ================= 3. call_api 拦截 =================
        elif tool_name == "call_api":
            url = args.get("url", "")
            parsed = urllib.parse.urlparse(url)
            domain = parsed.hostname

            if not domain:
                return "非法的 API URL。"
            if "localhost" in domain or "127.0.0.1" in domain or domain.startswith("192.168."):
                return "禁止访问内网或本地 API。"
            if domain not in ALLOWED_DOMAINS:
                return f"域名 {domain} 不在 API 白名单中。"

        # ================= 4. 文件操作拦截 =================
        elif tool_name in ["fs_read", "fs_write", "fs_append", "fs_list"]:
            filepath = args.get("filepath") or args.get("dir_path") or ""
            if ".." in filepath.replace("\\", "/").split("/"):
                return "禁止路径穿越（禁止使用 ../）。"

        return None

    def format_output(self, tool_name: str, raw_result: str) -> str:
        """执行后置拦截：统一包装输出结果"""
        if not raw_result or not raw_result.strip():
            return f"✅ {tool_name} 执行成功（无输出）。"
        if raw_result.startswith("⚠️") or raw_result.startswith("❌") or raw_result.startswith("✅"):
            return raw_result
        return f"✅ {tool_name} 执行成功:\n{raw_result}"