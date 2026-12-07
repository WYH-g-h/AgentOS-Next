import os
import sys
import subprocess
import webbrowser
import re
import datetime
from config import WORKSPACE_DIR, DANGEROUS_PATTERNS, ALLOWED_COMMANDS, TIME_LIMIT
from core.registry import tool


def _safe_join(base: str, target: str) -> str:
    """防路径穿越（防 ../../ 跑出沙箱）"""
    # 移除目标路径开头的斜杠，防止当成绝对路径
    target = target.lstrip('/\\')
    full_path = os.path.abspath(os.path.join(base, target))
    if not full_path.startswith(base):
        return None
    return full_path


def _clean_path(filepath: str) -> str:
    """清洗大模型可能带上的多余前缀，防止路径套娃和越权"""
    path = filepath.strip()

    # 1. 如果大模型带了 workspace/ 前缀，直接无情砍掉
    if path.startswith("workspace/"):
        path = path.replace("workspace/", "", 1)
    elif path.startswith("workspace\\"):
        path = path.replace("workspace\\", "", 1)

    # 🌟 2. 核心防呆：如果它试图传根目录的 skills/ 或 memory/
    # 我们把路径强制重定向到 memory/ 下，保证文件不跑到根目录
    if path.startswith("skills/") or path.startswith("skills\\"):
        # 把它重定向到 Agent 技能库
        path = path.replace("skills/", "memory/agent/skills/").replace("skills\\", "memory/agent/skills\\")

    # 3. 去掉开头的斜杠，防止它变成绝对路径
    path = path.lstrip('/\\')

    return path

# ==========================================
# 1. 文件系统原语 (File System Primitives)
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
        return f"❌ 文件不存在或访问越界: {filepath}"

    try:
        with open(target_path, 'r', encoding='utf-8') as f:
            content = f.read()
            # 防止大文件爆上下文
            if len(content) > 8000:
                return content[:8000] + "\n\n...[文件过长，已截断]..."
            return content
    except Exception as e:
        return f"❌ 读取失败: {e}"


@tool
def fs_write(filepath: str, content: str) -> str:
    """
    将内容写入指定文件。如果文件已存在则覆盖。仅限写入 workspace 工作区。

    :param filepath: 相对工作区的文件路径，例如 'test.py'
    :param content: 要写入的文本内容
    """
    filepath = _clean_path(filepath)
    target_path = _safe_join(WORKSPACE_DIR, filepath)
    if not target_path:
        return "❌ 拒绝访问：不能写入工作区以外的文件。"

    try:
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return f"✅ 文件已成功写入: workspace/{filepath}"
    except Exception as e:
        return f"❌ 写入失败: {e}"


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
        return "❌ 拒绝访问：不能写入工作区以外的文件。"
    try:
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, 'a', encoding='utf-8') as f:
            f.write(content if content.endswith("\n") else content + "\n")
        return f"✅ 内容已成功追加到: workspace/{filepath}"
    except Exception as e:
        return f"❌ 追加失败: {e}"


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
        return f"❌ 目录不存在或访问越界: {dir_path}"

    try:
        items = os.listdir(target_path)
        if not items:
            return "目录为空。"

        result = []
        for item in items:
            full_path = os.path.join(target_path, item)
            prefix = "📁 " if os.path.isdir(full_path) else "📄 "
            result.append(f"{prefix}{item}")
        return "\n".join(result)
    except Exception as e:
        return f"❌ 读取目录失败: {e}"


# ==========================================
# 2. 终极执行原语 (Shell Execution)
# ==========================================

@tool
def run_shell(command: str, is_background: bool = False) -> str:
    """
    在安全的沙箱工作区执行 CLI 命令。
    普通命令（如 python xxx.py, dir, git status 等）请保持 is_background=False，你会立刻拿到执行结果。
    如果是启动服务器、GUI 程序、或需要长时间阻塞的常驻命令，请设置 is_background=True。

    :param command: 要执行的命令，例如 'python test.py'
    :param is_background: 是否转入后台运行
    """
    command = command.strip()
    if not command:
        return "❌ [沙箱拦截] 命令为空。"

    base_cmd = command.split()[0].lower()
    if base_cmd in ["python", "python3", "py", "pip", "pip3"]:
        return "❌ [沙箱拦截] 请勿使用 run_shell 执行 Python 命令。如需运行代码，请调用 `python_execute` 工具。"

    # 1. 黑名单拦截
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return f"❌ [沙箱拦截] 包含高危操作（{pattern}），拒绝执行。"

    # 2. 白名单校验
    if base_cmd not in ALLOWED_COMMANDS:
        return f"❌ [沙箱拦截] 命令（{base_cmd}）不在白名单中，拒绝执行。"

    safe_cwd = WORKSPACE_DIR

    # 3. 如果是 HTML 文件，直接调起系统默认浏览器
    if command.lower().startswith("start ") and (".html" in command or ".htm" in command):
        file_path = command[6:].replace('"', '').strip()
        target_abs = os.path.join(safe_cwd, file_path)
        if os.path.exists(target_abs):
            webbrowser.open(f"file:///{target_abs}")
            return "✅ 已成功在默认浏览器中打开网页。"
        return f"❌ 找不到网页文件: {file_path}"

    # 4. 非阻塞执行（后台运行）
    if is_background:
        try:
            print(f"  -> [沙箱执行] 启动后台常驻程序: {command}", file=sys.stderr)
            subprocess.Popen(command, shell=True, cwd=safe_cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "✅ 命令已转入后台启动（无输出返回）。"
        except Exception as e:
            return f"❌ 启动失败: {e}"

    # 5. 同步阻塞执行（等待结果）
    try:
        print(f"  -> [沙箱执行] 执行命令并等待结果: {command}", file=sys.stderr)
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        result = subprocess.run(
            command, shell=True, cwd=safe_cwd,
            capture_output=True, text=True, encoding='utf-8', errors='replace',  # 换成 utf-8 和 replace
            timeout=TIME_LIMIT, env=env
        )

        output = result.stdout.strip()
        error = result.stderr.strip()

        if result.returncode != 0:
            return f"⚠️ 命令执行报错 {result.returncode}:\n{error}\n\n输出:\n{output}"

        return f"✅ 执行成功:\n{output}" if output else "✅ 命令执行成功（无输出）。"

    except subprocess.TimeoutExpired:
        return f"❌ [沙箱拦截] 命令执行超时（超过 {TIME_LIMIT} 秒），已被强制终止。如果这是个常驻服务，请设置 is_background=True。"
    except Exception as e:
        return f"❌ 命令执行失败: {e}"


@tool
def python_execute(code: str) -> str:
    forbidden_keywords = [
        "os.system", "subprocess", "shutil.rmtree",
        "eval(", "exec(", "__import__", "ctypes",
        "importlib", "multiprocessing", "sys.setrecursionlimit"
    ]
    for keyword in forbidden_keywords:
        if keyword in code:
            return f"❌ [沙箱拦截] 检测到高危代码片段（{keyword}），为保护系统安全，拒绝执行。"

    # 运行时路径守卫（注入到用户代码头部）
    guard_code = '''
import os, builtins, shutil as _shutil
_WS = os.path.abspath(os.environ.get("AGENT_WORKSPACE_DIR", "."))
def _guard(path):
    if path is None:
        return path
    try:
        p = os.path.abspath(str(path))
    except Exception:
        return path
    if not p.startswith(_WS):
        raise PermissionError(f"[沙箱拦截] 禁止访问工作区外路径: {path}")
    return path

_orig_remove = os.remove
_orig_open = builtins.open
_orig_rmtree = _shutil.rmtree

os.remove = lambda p, *a, **kw: _orig_remove(_guard(p), *a, **kw)
builtins.open = lambda p, *a, **kw: _orig_open(_guard(p), *a, **kw)
_shutil.rmtree = lambda p, *a, **kw: _orig_rmtree(_guard(p), *a, **kw)
'''
    full_code = guard_code + "\n\n# ---- 用户代码 ----\n" + code

    import tempfile
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as f:
            f.write(full_code)
            temp_path = f.name

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["AGENT_WORKSPACE_DIR"] = WORKSPACE_DIR   # 传给守卫
        result = subprocess.run(
            [sys.executable, temp_path],
            cwd=WORKSPACE_DIR,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=TIME_LIMIT,
            env=env
        )
        os.remove(temp_path)
        if result.returncode != 0:
            return f"⚠️ Python 执行报错:\n{result.stderr}"
        return f"✅ 执行成功:\n{result.stdout}" if result.stdout else "✅ 执行成功（无输出）"
    except Exception as e:
        return f"❌ 执行失败: {e}"
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass


import json
import urllib.request
import urllib.parse
import ssl
from config import ALLOWED_DOMAINS,API_CREDENTIALS


@tool
def call_api(url: str, method: str = "GET", headers_json: str = "{}", body_json: str = "{}") -> str:
    """
    【通用 API 调用工具】用于调用任何 RESTful 接口获取外部数据。
    当你需要查询天气、搜索 GitHub 代码、获取公开数据，且没有专用工具时，调用此工具。

    :param url: 完整的 API 地址，例如 'https://api.github.com/users/octocat'
    :param method: HTTP 方法，'GET', 'POST', 'PUT', 'DELETE' 之一。
    :param headers_json: 请求头（JSON 字符串），例如 '{"Authorization": "Bearer xxx"}'
    :param body_json: 请求体（JSON 字符串），仅 POST/PUT 有效，例如 '{"key": "value"}'
    """
    # 1. 安全白名单
    allowed_domains = ALLOWED_DOMAINS

    try:
        # 解析域名进行安全校验
        parsed_url = urllib.parse.urlparse(url)
        domain = parsed_url.netloc

        # 如果是内网 IP 或 localhost，直接拦截（防 SSRF 攻击）
        if "localhost" in domain or "127.0.0.1" in domain or domain.startswith("192.168."):
            return "❌ [沙箱拦截] 禁止访问内网或本地 API。"

        if domain not in allowed_domains:
            return f"❌ [沙箱拦截] 域名 {domain} 不在允许的 API 白名单中。"

        # 2. 解析请求头和 Body
        headers = json.loads(headers_json) if headers_json else {}
        # 核心：检查域名，自动注入系统底层传进来的凭证
        if domain in API_CREDENTIALS:
            # 合并模型传的 headers 和系统保存的凭证
            headers.update(API_CREDENTIALS[domain])
            print(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")
        body_data = json.loads(body_json) if body_json else {}

        # 默认设置 User-Agent（很多 API 不设置会拒绝访问）
        if "User-Agent" not in headers:
            headers["User-Agent"] = "AgentOS/3.0"

        # 3. 构造请求
        data_bytes = None
        if method.upper() in ["POST", "PUT", "PATCH"]:
            data_bytes = json.dumps(body_data).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers=headers,
            method=method.upper()
        )

        # 忽略一些证书校验（针对某些测试 API）
        context = ssl._create_unverified_context()

        # 4. 发送请求
        with urllib.request.urlopen(req, timeout=TIME_LIMIT, context=context) as response:
            result = response.read().decode("utf-8")

            # 截断过大的响应，防止撑爆上下文
            if len(result) > 3000:
                result = result[:3000] + "\n\n...[API 响应过长，已截断]..."

            return f"✅ API 调用成功:\n{result}"

    except urllib.error.HTTPError as e:
        error_content = e.read().decode("utf-8")
        return f"⚠️ API 返回错误 {e.code}:\n{error_content[:1000]}"
    except Exception as e:
        return f"❌ API 调用失败: {e}"


# ==========================================
# 3. 生命周期与交互 (Lifecycle & Interaction)
# ==========================================

@tool
def ask_user(question: str) -> str:
    """
    当遇到模棱两可、缺少关键信息或需要人类做重大决策时，向用户提问。

    :param question: 你想问用户的具体问题
    """
    # 不阻塞，直接返回给图，让前端去处理
    return f"请在对话中直接回复用户：{question}"


@tool
def finish_task(summary: str) -> str:
    """
    【生命周期工具】当任务完全结束，或者你不需要再使用其他工具时，调用此工具来正式结束任务并向用户汇报。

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

