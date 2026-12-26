# extensions/tools_native/efficiency_tools.py
"""
提效工具层（Efficiency Tools）：
对元工具的高频低风险封装——模型优先调用它们，减少试错和 token 消耗。

工具：
  - fs_read / fs_write / fs_append / fs_list   工作区文件读写（路径安全校验）
  - finish_task                                 任务闭环（生命周期）
  - get_current_date                            获取当前日期（日志命名用）
"""
import os
import datetime

from core.registry import tool
from extensions.native.system.paths import PathService

_paths = PathService()
WORKSPACE_DIR = _paths.workspace_dir


def _safe_join(base: str, target: str) -> str:
    """主进程（sandbox.confine）已做权限校验；这里绝对路径直接信任返回。"""
    if os.path.isabs(target):
        return os.path.abspath(target)
    target = target.lstrip('/\\')
    full_path = os.path.abspath(os.path.join(base, target))
    try:
        if os.path.commonpath([os.path.abspath(base), full_path]) != os.path.abspath(base):
            return None
    except ValueError:
        return None
    return full_path


def _clean_path(filepath: str) -> str:
    """清洗前缀；绝对路径直接返回（不走 skills/ 映射，主进程已校验）。"""
    if os.path.isabs(filepath):
        return filepath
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
# 1. 文件系统提效封装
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
    try:
        with open(target_path, 'r', encoding='utf-8') as f:
            return f.read()
    except UnicodeDecodeError:
        size = os.path.getsize(target_path)
        return (
            f"⚠️ 这是二进制文件（{size} 字节），fs_read 无法按文本读取。"
            f"请用 python_execute 处理（如 PIL 读图 / pandas 读表），或向用户说明。"
        )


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
# 2. 生命周期与日期工具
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