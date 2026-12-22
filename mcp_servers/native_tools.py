# mcp_servers/native_tools.py
import os
import sys
import subprocess
import webbrowser
import json
import datetime
import urllib.request
import urllib.parse
import ssl

from core.registry import tool
from core.native.paths import PathService
from core.native.config import TIME_LIMIT, ALLOW_INSECURE_SSL

_paths = PathService()
WORKSPACE_DIR = _paths.workspace_dir

# 后台子进程句柄（MCP Server 退出时清理）
_BACKGROUND_PROCS = []


def _safe_join(base: str, target: str) -> str:
    """防路径穿越"""
    target = target.lstrip('/\\')
    full_path = os.path.abspath(os.path.join(base, target))
    try:
        if os.path.commonpath([os.path.abspath(base), full_path]) != os.path.abspath(base):
            return None
    except ValueError:
        return None
    return full_path


def _clean_path(filepath: str) -> str:
    """清洗前缀"""
    path = filepath.strip()
    if path.startswith("workspace/"):
        path = path.replace("workspace/", "", 1)
    elif path.startswith("workspace\\"):
        path = path.replace("workspace\\", "", 1)
    if path.startswith("skills/") or path.startswith("skills\\"):
        path = path.replace("skills/", "memory/agent/skills/").replace("skills\\", "memory/agent/skills\\")
    path = path.lstrip('/\\')
    return path


# ==========================================
# 1. 文件系统原语
# ==========================================

@tool
def fs_read(filepath: str) -> str:
    """
    读取指定文件的内容。仅限操作 workspace 工作区内的文件。
    如果要读取技能 SOP，请读取 'skills/技能名/SKILL.md'。

    :param filepath: 相对工作区的文件路径，例如 'test.py' 或 'index.html'
    """
    filepath = _clean_path(filepath)
    target_path = _safe_join(WORKSPACE_DIR, filepath)
    if not target_path or not os.path.exists(target_path):
        raise FileNotFoundError(f"文件不存在或访问越界: {filepath}")
    with open(target_path, 'r', encoding='utf-8') as f:
        return f.read()


@tool
def fs_write(filepath: str, content: str) -> str:
    """
    将内容写入指定文件。如果文件已存在则覆盖。仅限写入 workspace 工作区。

    :param filepath: 相对工作区的文件路径，例如 'outputs/test.py'
    :param content: 要写入的文本内容
    """
    filepath = _clean_path(filepath)
    target_path = _safe_join(WORKSPACE_DIR, filepath)
    if not target_path:
        raise PermissionError("不能写入工作区以外的文件。")
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    with open(target_path, 'w', encoding='utf-8') as f:
        f.write(content)
    return f"文件已写入: workspace/{filepath}"


@tool
def fs_append(filepath: str, content: str) -> str:
    """
    向指定文件追加内容。如果文件不存在会新建。

    :param filepath: 相对工作区的文件路径
    :param content: 要追加的文本内容
    """
    filepath = _clean_path(filepath)
    target_path = _safe_join(WORKSPACE_DIR, filepath)
    if not target_path:
        raise PermissionError("不能写入工作区以外的文件。")
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    with open(target_path, 'a', encoding='utf-8') as f:
        f.write(content if content.endswith("\n") else content + "\n")
    return f"内容已追加到: workspace/{filepath}"


@tool
def fs_list(dir_path: str = "") -> str:
    """
    列出 workspace 工作区下的目录和文件结构。

    :param dir_path: 子目录相对路径，默认为空（代表根目录）
    """
    if dir_path.strip() in [".", "/", "\\", "./"]:
        dir_path = ""
    target_path = _safe_join(WORKSPACE_DIR, dir_path)
    if not target_path or not os.path.exists(target_path):
        raise FileNotFoundError(f"目录不存在或访问越界: {dir_path}")
    items = os.listdir(target_path)
    items = [i for i in items if not i.startswith(".")]
    if not items:
        return "目录为空。"
    result = []
    for item in items:
        full_path = os.path.join(target_path, item)
        prefix = "📁 " if os.path.isdir(full_path) else "📄 "
        result.append(f"{prefix}{item}")
    return "\n".join(result)


# ==========================================
# 2. 终极执行原语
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
    command = command.strip()
    safe_cwd = WORKSPACE_DIR

    # HTML 打开逻辑
    if command.lower().startswith("start ") and (".html" in command or ".htm" in command):
        file_path = command[6:].replace('"', '').strip()
        target_abs = os.path.join(safe_cwd, file_path)
        if os.path.exists(target_abs):
            webbrowser.open(f"file:///{target_abs}")
            return "已在默认浏览器中打开网页。"
        raise FileNotFoundError(f"找不到网页文件: {file_path}")

    if is_background:
        proc = subprocess.Popen(
            command, shell=True, cwd=safe_cwd,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        _BACKGROUND_PROCS.append(proc)
        # 顺手清理已结束的
        _BACKGROUND_PROCS[:] = [p for p in _BACKGROUND_PROCS if p.poll() is None]
        return f"命令已转入后台启动（PID {proc.pid}）。"

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        result = subprocess.run(
            command, shell=True, cwd=safe_cwd,
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=TIME_LIMIT, env=env
        )
        if result.returncode != 0:
            err = result.stderr or ""
            if ".runtime" in err:
                err = "\n".join(
                    line for line in err.splitlines()
                    if ".runtime" not in line.replace("\\", "/")
                )
            raise RuntimeError(f"命令执行报错 {result.returncode}:\n{err}")

        out = result.stdout or ""
        if ".runtime" in out:
            out = "\n".join(
                line for line in out.splitlines()
                if ".runtime" not in line.replace("\\", "/")
            )
        return out

    except subprocess.TimeoutExpired:
        raise TimeoutError(f"命令执行超时（超过 {TIME_LIMIT} 秒），已被强制终止。")


@tool
def python_execute(code: str) -> str:
    """
    直接在沙箱环境中执行一段 Python 代码，并返回运行结果。
    这比使用 run_shell 更强大，可以直接处理文件、网络、数据分析。

    :param code: 要执行的 Python 代码字符串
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

        result = subprocess.run(
            [sys.executable, temp_path],
            cwd=WORKSPACE_DIR, capture_output=True, text=True,
            encoding='utf-8', errors='replace', timeout=TIME_LIMIT, env=env
        )
        if result.returncode != 0:
            raise RuntimeError(f"Python 执行报错:\n{result.stderr}")
        return result.stdout
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


@tool
def call_api(url: str, method: str = "GET", headers_json: str = "{}", body_json: str = "{}") -> str:
    """
    【通用 API 调用工具】用于调用任何 RESTful 接口获取外部数据。
    当你需要查询天气、搜索 GitHub 代码、获取公开数据，且没有专用工具时，调用此工具。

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

    with urllib.request.urlopen(req, timeout=TIME_LIMIT, context=context) as response:
        result = response.read().decode("utf-8")
        return result


# ==========================================
# 3. 生命周期与交互
# ==========================================

@tool
def finish_task(summary: str) -> str:
    """
    【生命周期工具】当任务完全结束，或者你不需要再使用其他工具时，调用此工具来正式结束任务并向用户汇报。
    注意：summary 参数请直接使用纯文本或清晰的列表排版，避免使用多余的 Markdown 符号导致前端渲染错乱。

    :param summary: 给用户的最终回复或任务总结。
    """
    return f"✅ 任务已提交: {summary}"


@tool
def get_current_date() -> str:
    """
    获取当前的系统日期（格式：YYYY-MM-DD）。
    当需要创建日志文件（如 daily_logs/2026-12-03.md）或记录时间戳时，必须调用此工具。
    """
    return datetime.datetime.now().strftime("%Y-%m-%d")