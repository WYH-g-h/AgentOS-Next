import requests
import subprocess
import sys
import os
import re
import webbrowser
from config import BASE_DIR,DANGEROUS_PATTERNS, ALLOWED_COMMANDS, WORK_SPACE

TIME_LIMIT=10


def call_api(url: str, method: str = "GET", json_body: dict = None) -> str:
    """向指定的 URL 发起 HTTP 请求（GET/POST）。

    :param url: 要请求的完整 URL 地址，例如 'https://api.github.com'
    :param method: HTTP 请求方法，可选 'GET' 或 'POST'，默认为 'GET'
    :param json_body: 当使用 POST 方法时，需要提交的 JSON 数据字典，默认为 None
    """
    try:
        if method.upper() == "GET":
            res = requests.get(url, timeout=TIME_LIMIT)
        elif method.upper() == "POST":
            # 🌟 核心：如果大模型传了字符串，帮它转成字典
            if isinstance(json_body, str):
                try:
                    import json
                    json_body = json.loads(json_body)
                except:
                    json_body = {}
            res = requests.post(url, json=json_body, timeout=TIME_LIMIT)
        else:
            return "目前仅支持 GET 和 POST 方法。"
        return f"状态码: {res.status_code}\n返回内容: {res.text[:500]}"  # 截断返回内容防止爆上下文
    except Exception as e:
        return f"API 调用失败: {e}"


def run_windows_cmd(command: str) -> str:
    """
    在安全的沙箱工作区执行 CMD 命令。
    """
    command = command.strip()
    if not command:
        return "❌ [沙箱拦截] 命令为空。"

    # 1. 最优先拦截 Web 服务器
    if "http.server" in command or "npm run" in command or "flask run" in command:
        return "❌ [沙箱拦截] 禁止启动常驻 Web 服务器。请直接使用 `start 文件名.html` 打开本地网页。"

    # 2. 黑名单拦截
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return f"❌ [沙箱拦截] 包含高危操作（{pattern}），拒绝执行。"

    # 3. 白名单校验
    base_cmd = command.split()[0].lower()
    if base_cmd not in ALLOWED_COMMANDS:
        return f"❌ [沙箱拦截] 命令（{base_cmd}）不在白名单中，拒绝执行。"

    safe_cwd = WORK_SPACE["read_limit"]

    # 4. 处理 start 命令（智能拦截与转换）
    if command.lower().startswith("start "):
        # 提取路径（去掉 start 和可能的双引号）
        file_path = command[6:].replace('"', '').strip()

        # 如果是 HTML 文件，直接用 webbrowser 打开（最稳定）
        if file_path.endswith(".html") or file_path.endswith(".htm"):
            target_abs = os.path.join(safe_cwd, file_path)
            if os.path.exists(target_abs):
                webbrowser.open(f"file:///{target_abs}")
                return "✅ 已成功在默认浏览器中打开网页。"
            else:
                return f"❌ 找不到网页文件: {file_path}"

        # 其他程序，用 Popen 且屏蔽输出，防止污染管道
        try:
            subprocess.Popen(command, shell=True, cwd=safe_cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "✅ 已成功调用系统命令打开。"
        except Exception as e:
            return f"❌ 打开失败: {e}"

    # 5. 针对 Python 桌面应用（Pygame等）的特殊非阻塞处理
    if command.lower().startswith("python ") and ".py" in command:
        try:
            print(f"  -> [沙箱执行] 启动 Python 桌面应用（非阻塞）: {command}", file=sys.stderr)
            # 核心：屏蔽输出，防止 Pygame 的 print 干扰 MCP 通信
            subprocess.Popen(command, shell=True, cwd=safe_cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "✅ 已成功启动 Python 图形界面程序（如果是游戏，请在弹出的窗口中进行游玩）。"
        except Exception as e:
            return f"❌ 启动失败: {e}"

    # 6. 其他普通命令，同步执行并等待结果
    try:
        print(f"  -> [沙箱执行] 在 {safe_cwd} 目录下执行: {command}", file=sys.stderr)
        # 🌟 修复 Bug：删掉 DEVNULL，保留 capture_output 才能拿到结果！
        result = subprocess.run(
            command,
            shell=True,
            cwd=safe_cwd,
            capture_output=True,
            text=True,
            encoding='gbk',
            errors='ignore',
            timeout=TIME_LIMIT
        )
        print(f"  -> [沙箱返回] stdout: {result.stdout}, stderr: {result.stderr}", file=sys.stderr)

        output = result.stdout
        error = result.stderr
        if result.returncode != 0:
            return f"⚠️ 命令执行返回了错误代码 {result.returncode}:\n{error}\n\n输出:\n{output}"
        return f"✅ 执行成功:\n{output}" if output else "✅ 命令执行成功（无输出）。"

    except subprocess.TimeoutExpired:
        return f"❌ [沙箱拦截] 命令执行超时（超过 {TIME_LIMIT} 秒），已被强制终止。"
    except Exception as e:
        return f"❌ 命令执行失败: {e}"