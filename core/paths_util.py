# core/paths_util.py
"""
内核最小路径工具（纯 os/sys，不依赖任何扩展）。
用途：项目根定位、打包态判断。内核与扩展都可复用。
"""
import os
import sys

_ANCHORS = ("requirements.txt", "README.md", ".git", "streamlit_app.py")


def is_frozen() -> bool:
    """PyInstaller / Nuitka 等打包后的运行态。"""
    return getattr(sys, "frozen", False)


def find_base_dir(start: str | None = None) -> str:
    """
    从 start 向上找，碰到任一锚点即认定为项目根。
    :param start: 起点目录；默认用本文件所在目录（core/）的父目录即项目根候选
    """
    if start is None:
        start = os.path.dirname(os.path.abspath(__file__))
    cur = os.path.abspath(start)
    while True:
        for name in _ANCHORS:
            if os.path.exists(os.path.join(cur, name)):
                return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError(f"找不到项目根（锚点 {_ANCHORS} 均未命中），起点: {start}")
        cur = parent


def frozen_base_dir() -> str:
    """打包运行态的项目根：优先 sys._MEIPASS（PyInstaller），否则 exe 所在目录。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return os.path.abspath(meipass)
    return os.path.dirname(os.path.abspath(sys.executable))


def resolve_base_dir(explicit: str | None = None) -> str:
    """
    统一解析项目根：显式参数 > env AGENT_BASE_DIR > 打包态 > 锚点查找。
    """
    if explicit:
        return os.path.abspath(explicit)
    env = os.environ.get("AGENT_BASE_DIR")
    if env:
        return os.path.abspath(env)
    if is_frozen():
        return frozen_base_dir()
    return find_base_dir()
