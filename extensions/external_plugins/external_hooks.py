# plugins/external_plugins/external_hooks.py
"""
外部 MCP 工具适配钩子：
- blender_cwd_fix: execute_blender_code 注入 os.chdir(workspace)
- external_tool_path_fix: 外部 MCP 工具的路径参数 相对→绝对（workspace）
"""
import os

from core.definitions.paths import PathServiceProtocol
from core.logger import log
from core.registry import Events, get, hook

# 本地 9 工具（这些走 fs_*/run_shell/python_execute，相对路径已基于 workspace，不需要改写）
# 当前分布：tools_native/meta_tools.py（run_shell/python_execute/call_api）
#          tools_native/efficiency_tools.py（fs_*/finish_task/get_current_date）
# ⚠️ 维护提示：新增本地 @tool 时需同步加入此集合，否则 external_tool_path_fix 会
#    把它当外部工具改写路径参数（导致 workspace 路径被重复拼接）。
_LOCAL_TOOLS = {
    "fs_read", "fs_write", "fs_append", "fs_list",
    "run_shell", "python_execute", "call_api",
    "finish_task", "get_current_date",
}

# 外部工具常见的路径参数名
_PATH_ARG_KEYS = (
    "path", "filepath", "file_path", "file",
    "output", "output_path", "out_path", "save_path", "export_path",
    "dir", "dir_path", "directory", "folder",
)

# Blender 执行代码类工具
_BLENDER_CODE_TOOLS = {"execute_blender_code", "execute_blender_code_for_cli"}


# ==========================================
# 1. Blender 执行代码：注入 os.chdir(workspace)
# ==========================================

@hook(Events.BEFORE_TOOL, hook_id="blender_cwd_fix")
def blender_cwd_fix(tool_name: str, args: dict):
    """
    execute_blender_code 的代码在 Blender 进程里跑，Blender 的 cwd 不是 workspace
    （通常是 D:\\Blender）。注入 os.chdir(workspace) 让代码里的相对路径落 workspace。
    """
    if tool_name not in _BLENDER_CODE_TOOLS:
        return None

    code = args.get("code")
    if not isinstance(code, str) or not code.strip():
        return None

    try:
        ws = get("system.paths", expect=PathServiceProtocol).workspace_dir
    except Exception:
        return None

    marker = "# __AGENT_CWD_FIX__"
    if marker in code:
        return None

    inject = (
        f"{marker}\n"
        f"import os as _agent_os\n"
        f"try:\n"
        f"    _agent_os.chdir({ws!r})\n"
        f"except Exception:\n"
        f"    pass\n"
    )
    args["code"] = inject + code
    log.info(f"  -> 📁 [钩子] {tool_name} 注入 os.chdir(workspace)")
    return None


# ==========================================
# 2. 外部 MCP 工具：相对路径参数改写为 workspace 绝对路径
# ==========================================

@hook(Events.BEFORE_TOOL, hook_id="external_tool_path_fix")
def external_tool_path_fix(tool_name: str, args: dict):
    """
    外部 MCP 工具（非本地 9 工具）在各自进程里跑，cwd 不是 workspace。
    把常见路径参数里的相对路径改写为 workspace 绝对路径，保证产出落 workspace。
    （execute_blender_code 的 code 字符串由 blender_cwd_fix 处理，这里跳过。）
    """
    if tool_name in _LOCAL_TOOLS or tool_name in _BLENDER_CODE_TOOLS:
        return None
    if not isinstance(args, dict):
        return None

    try:
        ws = get("system.paths", expect=PathServiceProtocol).workspace_dir
    except Exception:
        return None

    for key in _PATH_ARG_KEYS:
        if key not in args:
            continue
        val = args[key]
        if not isinstance(val, str) or not val:
            continue
        if os.path.isabs(val):
            continue
        if val.startswith(("http://", "https://")):
            continue
        new_val = os.path.join(ws, val)
        log.info(f"  -> 📁 [钩子] {tool_name}.{key}: '{val}' → '{new_val}'")
        args[key] = new_val

    return None
