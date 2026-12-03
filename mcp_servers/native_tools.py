import os
import sys
import subprocess
import webbrowser
import re
from config import BASE_DIR, WORK_SPACE, DANGEROUS_PATTERNS, ALLOWED_COMMANDS, TIME_LIMIT

# 获取绝对的工作区路径
SAFE_WORKSPACE = os.path.abspath(WORK_SPACE["read_limit"])
os.makedirs(SAFE_WORKSPACE, exist_ok=True)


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

def fs_read(filepath: str) -> str:
    """
    读取指定文件的内容。仅限操作 workspace 工作区内的文件。
    如果要读取技能 SOP，请读取 'skills/技能名/SKILL.md'。

    :param filepath: 相对工作区的文件路径，例如 'test.py' 或 'index.html'
    """
    filepath = _clean_path(filepath)
    # 兼容 skills 目录（允许读取技能配置）
    if filepath.startswith("skills/"):
        target_path = os.path.join(BASE_DIR, filepath)
    else:
        target_path = _safe_join(SAFE_WORKSPACE, filepath)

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


def fs_write(filepath: str, content: str) -> str:
    """
    将内容写入指定文件。如果文件已存在则覆盖。仅限写入 workspace 工作区。

    :param filepath: 相对工作区的文件路径，例如 'test.py'
    :param content: 要写入的文本内容
    """
    filepath = _clean_path(filepath)
    target_path = _safe_join(SAFE_WORKSPACE, filepath)
    if not target_path:
        return "❌ 拒绝访问：不能写入工作区以外的文件。"

    try:
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return f"✅ 文件已成功写入: workspace/{filepath}"
    except Exception as e:
        return f"❌ 写入失败: {e}"


def fs_list(dir_path: str = "") -> str:
    """
    列出 workspace 工作区下的目录和文件结构。

    :param dir_path: 子目录相对路径，默认为空（代表根目录）
    """
    if dir_path.strip() in [".", "/", "\\", "./"]:
        dir_path = ""
    target_path = _safe_join(SAFE_WORKSPACE, dir_path)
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

def run_shell(command: str) -> str:
    """
    在安全的沙箱工作区（workspace）执行 CMD 命令。
    当你需要运行代码（python xxx.py）、查看环境、或者使用 start 打开网页时，使用此工具。
    注意：禁止启动常驻 Web 服务器（如 python -m http.server）。

    :param command: 要执行的命令，例如 'python test.py' 或 'start index.html'
    """
    command = command.strip()
    if not command:
        return "❌ 命令为空。"

    # 1. 拦截 Web 服务器
    if "http.server" in command or "npm run" in command or "flask run" in command:
        return "❌ [沙箱拦截] 禁止启动常驻 Web 服务器。请直接使用 `start 文件名.html` 打开网页。"

    # 2. 黑名单拦截
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return f"❌ [沙箱拦截] 包含高危操作（{pattern}），拒绝执行。"

    # 3. 白名单校验（提取第一个词）
    base_cmd = command.split()[0].lower()
    if base_cmd not in ALLOWED_COMMANDS:
        return f"❌ [沙箱拦截] 命令（{base_cmd}）不在白名单中，拒绝执行。"

    # 4. 智能处理 start 命令（打开网页）
    if command.lower().startswith("start "):
        file_path = command[6:].replace('"', '').strip()
        target_abs = _safe_join(SAFE_WORKSPACE, file_path)

        if target_abs and os.path.exists(target_abs) and (target_abs.endswith(".html") or target_abs.endswith(".htm")):
            webbrowser.open(f"file:///{target_abs}")
            return "✅ 已成功在默认浏览器中打开网页。"
        else:
            return f"❌ 找不到网页文件: {file_path}"

    # 5. 非阻塞执行（针对 Pygame 等 GUI 程序，或者长时间运行的脚本）
    # 如果你需要程序在后台一直跑，或者它是个图形界面，用 Popen
    if command.lower().startswith("python ") and ".py" in command:
        try:
            # stdout/stderr 重定向到黑洞，防止污染 MCP 通信管道
            subprocess.Popen(
                command, shell=True, cwd=SAFE_WORKSPACE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return "✅ 已成功在后台启动 Python 程序（如果是 GUI 或游戏，请在弹出的窗口中查看）。"
        except Exception as e:
            return f"❌ 启动失败: {e}"

    # 6. 阻塞执行（针对需要立刻拿到结果的普通命令，如 dir, ping 等）
    try:
        print(f"  -> [沙箱执行] 在 {SAFE_WORKSPACE} 目录下执行: {command}", file=sys.stderr)
        result = subprocess.run(
            command, shell=True, cwd=SAFE_WORKSPACE,
            capture_output=True, text=True, encoding='gbk', errors='ignore',
            timeout=TIME_LIMIT
        )

        output = result.stdout.strip()
        error = result.stderr.strip()

        if result.returncode != 0:
            return f"⚠️ 命令执行返回错误代码 {result.returncode}:\n{error}\n\n输出:\n{output}"
        return f"✅ 执行成功:\n{output}" if output else "✅ 命令执行成功（无输出）。"
    except subprocess.TimeoutExpired:
        return f"❌ [沙箱拦截] 命令执行超时（超过 {TIME_LIMIT} 秒），已被强制终止。"
    except Exception as e:
        return f"❌ 命令执行失败: {e}"


# ==========================================
# 3. 生命周期与交互 (Lifecycle & Interaction)
# ==========================================

def ask_user(question: str) -> str:
    """
    当遇到模棱两可、缺少关键信息或需要人类做重大决策时，向用户提问。

    :param question: 你想问用户的具体问题
    """
    # 不阻塞，直接返回给图，让前端去处理
    return f"请在对话中直接回复用户：{question}"


def finish_task(summary: str) -> str:
    """
    【生命周期工具】当任务完全结束，或者你不需要再使用其他工具时，调用此工具来正式结束任务并向用户汇报。

    :param summary: 给用户的最终回复或任务总结。
    """
    return f"✅ 任务已提交: {summary}"

import datetime

def get_current_date() -> str:
    """
    获取当前的系统日期（格式：YYYY-MM-DD）。
    当需要创建日志文件（如 daily_logs/2026-12-03.md）或记录时间戳时，必须调用此工具。
    """
    return datetime.datetime.now().strftime("%Y-%m-%d")

