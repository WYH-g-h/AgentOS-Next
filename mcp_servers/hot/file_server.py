import os
import glob
from config import WORK_SPACE,PROTECTED_NAMES


def read_file(filepath: str) -> str:
    """读取指定路径的文件内容。

    :param filepath: 要读取的文件相对路径（相对于项目根目录），例如 'config.py' 或 'skills/email_writer/SKILL.md'
    """
    # 安全限制
    safe_dir = WORK_SPACE["read_limit"]
    if filepath.startswith("workspace/"):
        filepath = filepath.replace("workspace/", "")

    safe_path = os.path.join(safe_dir, filepath)
    if not os.path.abspath(safe_path).startswith(safe_dir):
        return "❌ 拒绝访问：不能读取工作区以外的文件。"
    if not os.path.exists(safe_path):
        return f"文件不存在: {filepath}"
    try:
        with open(safe_path, 'r', encoding='utf-8') as f:
            content = f.read()
            # 截断超过 8000 字符的文件
            if len(content) > 8000:
                return content[:8000] + "\n\n... (文件过长，已截断)"
            return content
    except Exception as e:
        return f"读取失败: {e}"


def search_in_file(keyword: str, filepath: str) -> str:
    """在指定文件中搜索关键字，返回包含该关键字的行号及内容。

    :param keyword: 要搜索的关键字或短语
    :param filepath: 要搜索的文件相对路径，例如 'app.py'
    """
    content = read_file(filepath)
    if "失败" in content or "不存在" in content:
        return content

    results = []
    for i, line in enumerate(content.split('\n'), 1):
        if keyword in line:
            results.append(f"第 {i} 行: {line.strip()}")

    return "\n".join(results) if results else f"在 {filepath} 中未找到 '{keyword}'。"


def local_write_file(filepath: str, content: str) -> str:
    """
    【本地原生工具】将内容写入到安全的 workspace 目录中的文件里。
    （注意：这是首选的文件写入工具，官方工具已被禁用）

    :param filepath: 文件名或相对路径，例如 'test.py'
    :param content: 要写入的文本内容
    """
    # 强行锁死在 workspace 目录
    safe_dir = WORK_SPACE["write_limit"]

    # 如果大模型传了 workspace/xxx，帮它把前缀去掉
    if filepath.startswith("workspace/"):
        filepath = filepath.replace("workspace/", "")

    target_path = os.path.join(safe_dir, filepath)

    # 防止路径穿越（比如 ../../app.py）
    if not os.path.abspath(target_path).startswith(safe_dir):
        return "❌ 拒绝访问：不能写入工作区以外的文件。"

    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    with open(target_path, 'w', encoding='utf-8') as f:
        f.write(content)

    return f"✅ 文件已成功写入: workspace/{filepath}\n你可以直接调用 run_windows_cmd 执行 `python {filepath}` 来运行它。"


def list_directory(dir_path: str = "") -> str:
    """
    列出 workspace 目录下的文件和文件夹。

    :param dir_path: 子目录相对路径，例如 'sub_folder'，默认为空（列出根目录）
    """
    safe_dir = WORK_SPACE["read_limit"]
    target_dir = os.path.join(safe_dir, dir_path.lstrip('/\\'))

    if not os.path.abspath(target_dir).startswith(safe_dir):
        return "❌ 拒绝访问：不能查看工作区以外的目录。"

    if not os.path.exists(target_dir):
        return f"❌ 目录不存在: {dir_path}"

    try:
        items = os.listdir(target_dir)
        if not items:
            return "目录为空。"
        result = []
        for item in items:
            full_path = os.path.join(target_dir, item)
            prefix = "📁 " if os.path.isdir(full_path) else "📄 "
            result.append(f"{prefix}{item}")
        return "\n".join(result)
    except Exception as e:
        return f"❌ 读取目录失败: {e}"
