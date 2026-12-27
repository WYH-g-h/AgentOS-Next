# extensions/tools_native/meta_tools.py
"""
元工具层（Meta Tools）：
最底层的通用执行原语，能表达任意外部动作。
提效工具不足以完成任务时，由元工具兜底。

工具：
  - run_shell        执行 CLI 命令（受沙箱白名单/黑名单约束）
  - python_execute   执行 Python 代码（AST 沙箱 + 运行时 open/sqlite 包装）
  - call_api         调用 RESTful API（域名白名单 + 方法策略 + SSL 校验）
"""
import json
import os
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

from core.registry import tool
from extensions.native.system.config import ALLOW_INSECURE_SSL, TIME_LIMIT
from extensions.native.system.paths import PathService

_paths = PathService()
WORKSPACE_DIR = _paths.workspace_dir

# 后台子进程句柄（MCP Server 退出时清理）
_BACKGROUND_PROCS = []


def _append_bg(proc):
    _BACKGROUND_PROCS.append(proc)
    _BACKGROUND_PROCS[:] = [p for p in _BACKGROUND_PROCS if p.poll() is None]


def _decode_bytes(raw: bytes) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    import locale
    for enc in ("utf-8", "utf-8-sig", locale.getpreferredencoding(False) or "gbk"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _filter_runtime(text: str) -> str:
    """过滤含 .runtime 的行，避免模型从 shell 输出看到内部目录。"""
    if not text or ".runtime" not in text:
        return text
    return "\n".join(
        line for line in text.splitlines()
        if ".runtime" not in line.replace("\\", "/")
    )


# ==========================================
# 1. Shell 执行原语
# ==========================================

@tool
def run_shell(command: str, is_background: bool = False) -> str:
    """
    在安全的沙箱工作区执行 CLI 命令。
    普通命令（如 python xxx.py, dir, git status 等）请保持 is_background=False，你会立刻拿到执行结果。
    如果是启动服务器、GUI 程序、或需要长时间阻塞的常驻命令，请设置 is_background=True。

    :param command: 要执行的命令，例如 'dir' 或 'git status'
    :param is_background: 是否转入后台运行
    """
    import webbrowser

    command = command.strip()
    safe_cwd = WORKSPACE_DIR

    # HTML 打开逻辑
    if command.lower().startswith("start ") and (".html" in command or ".htm" in command):
        file_path = command[6:].replace('"', '').strip()
        # 防路径穿越：必须落在 workspace 内（对齐沙箱语义）
        base = os.path.abspath(safe_cwd)
        target_abs = os.path.abspath(os.path.join(base, file_path))
        try:
            inside = os.path.commonpath([base, target_abs]) == base
        except ValueError:
            inside = False
        if not inside:
            raise PermissionError(f"禁止打开工作区以外的文件: {file_path}")
        if os.path.exists(target_abs):
            webbrowser.open(f"file:///{target_abs}")
            return "已在默认浏览器中打开网页。"
        raise FileNotFoundError(f"找不到网页文件: {file_path}")

    if is_background:
        proc = subprocess.Popen(
            command, shell=True, cwd=safe_cwd,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        _append_bg(proc)
        return f"命令已转入后台启动（PID {proc.pid}）。"

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        result = subprocess.run(
            command, shell=True, cwd=safe_cwd,
            capture_output=True, timeout=TIME_LIMIT, env=env
        )
        stdout_text = _filter_runtime(_decode_bytes(result.stdout))
        stderr_text = _filter_runtime(_decode_bytes(result.stderr))
        if result.returncode != 0:
            raise RuntimeError(f"命令执行报错 {result.returncode}:\n{stderr_text}")
        return stdout_text

    except subprocess.TimeoutExpired:
        raise TimeoutError(f"命令执行超时（超过 {TIME_LIMIT} 秒），已被强制终止。")


# ==========================================
# 2. Python 执行原语
# ==========================================

@tool
def python_execute(code: str, is_background: bool = False) -> str:
    """
    直接在沙箱环境中执行一段 Python 代码，并返回运行结果。
    这比使用 run_shell 更强大，可以直接处理文件、网络、数据分析。
    如果是启动服务器、GUI 程序或长耗时任务，设置 is_background=True。

    :param code: 要执行的 Python 代码字符串
    :param is_background: 是否转入后台运行（后台时不返回 stdout）
    """
    import tempfile
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as f:
            f.write(code)
            temp_path = f.name

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["AGENT_WORKSPACE_DIR"] = WORKSPACE_DIR

        if is_background:
            # 后台运行：输出丢弃，退出后临时文件由系统清理或保留（避免立即删导致进程还没读）
            proc = subprocess.Popen(
                [sys.executable, temp_path],
                cwd=WORKSPACE_DIR,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=env
            )
            _append_bg(proc)
            return f"Python 代码已转入后台启动（PID {proc.pid}）。如需看输出请把结果写入 outputs/ 后用 fs_read 查看。"

        result = subprocess.run(
            [sys.executable, temp_path],
            cwd=WORKSPACE_DIR, capture_output=True,
            timeout=TIME_LIMIT, env=env
        )
        stdout_text = _decode_bytes(result.stdout)
        stderr_text = _decode_bytes(result.stderr)
        if result.returncode != 0:
            raise RuntimeError(f"Python 执行报错:\n{stderr_text}")
        return stdout_text
    finally:
        # 后台模式不删临时文件（进程还在跑）；前台模式删掉
        if temp_path and os.path.exists(temp_path) and not is_background:
            try:
                os.remove(temp_path)
            except Exception:
                pass


# ==========================================
# 3. API 调用原语
# ==========================================

@tool
def call_api(url: str, method: str = "GET", headers_json: str = "{}", body_json: str = "{}") -> str:
    """
    【通用 API 调用工具】用于调用任何 RESTful 接口获取外部数据。
    当你需要查询天气、搜索 GitHub 代码、获取公开数据，且没有专用工具时，调用此工具。
    默认只允许 GET/HEAD/OPTIONS；写操作（POST/PUT/PATCH/DELETE）需在 sandbox_policy.json 显式解锁。

    注意：
    - 返回 404/405 通常表示端点不存在或不支持该方法，不要反复重试同一 URL+method 组合；
    - 如果返回内容没有变化（比如加了 query 参数但返回相同数据），说明该端点不支持这些参数，
      不要继续叠加参数重试；换思路或直接向用户说明。

    :param url: 完整的 API 地址，例如 'https://api.github.com/users/octocat'
    :param method: HTTP 方法，'GET', 'POST', 'PUT', 'DELETE' 之一。
    :param headers_json: 请求头（JSON 字符串），例如 '{"Accept": "application/json"}'
    :param body_json: 请求体（JSON 字符串），仅 POST/PUT 有效，例如 '{"key": "value"}'
    """
    headers = json.loads(headers_json) if headers_json else {}
    body_data = json.loads(body_json) if body_json else {}

    if "User-Agent" not in headers:
        headers["User-Agent"] = "AgentOS/4.0"

    data_bytes = None
    if method.upper() in ["POST", "PUT", "PATCH"]:
        data_bytes = json.dumps(body_data).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
    context = ssl._create_unverified_context() if ALLOW_INSECURE_SSL else ssl.create_default_context()

    try:
        with urllib.request.urlopen(req, timeout=TIME_LIMIT, context=context) as response:
            text = response.read().decode("utf-8", errors="replace")
            if len(text) > 15000:
                try:
                    data = json.loads(text)
                    if isinstance(data, list):
                        return json.dumps(
                            {"_truncated": True, "_total": len(data), "_sample": data[:3]},
                            ensure_ascii=False
                        )[:15000]
                    if isinstance(data, dict):
                        return json.dumps(
                            {"_truncated": True, "_keys": list(data.keys())[:20],
                             "_sample": {k: str(v)[:200] for k, v in list(data.items())[:10]}},
                            ensure_ascii=False
                        )[:15000]
                except Exception:
                    pass
                return text[:15000] + "\n...[响应过长，已截断]..."
            return text
    except urllib.error.HTTPError as e:
        # HTTP 错误不抛异常，读出响应体后作为字符串返回，让模型能判断是端点问题还是参数问题
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        reason = getattr(e, "reason", "") or ""
        return f"HTTP {e.code} {reason}\n响应体:\n{body[:2000]}"
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", str(e))
        return f"网络错误: {reason}"
