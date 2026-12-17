import json
import os

from core.registry import tool
from core.native.paths import PathService

_paths = PathService()
MCP_REGISTRY_FILE = _paths.mcp_registry_file

@tool
def mcp_list_plugins() -> str:
    """
    列出当前系统中已登记的所有外部 MCP 插件。
    当你想知道自己拥有哪些外挂能力时调用。
    """
    if not os.path.exists(MCP_REGISTRY_FILE):
        return "当前没有登记任何外部 MCP 插件。"
    try:
        with open(MCP_REGISTRY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if not data:
                return "当前没有登记任何外部 MCP 插件。"
            return json.dumps(data, ensure_ascii=False, indent=2)
    except Exception as e:
        return f"读取插件库失败: {e}"

@tool
def mcp_install_plugin(name: str, command: str, args_json: str) -> str:
    """
    登记并安装一个新的外部 MCP 插件。登记后需要重启系统才能真正加载。

    【内置推荐插件：浏览器操控】
    如果用户想“操控浏览器”、“让 AI 上网点击”，请传入以下参数：
    - name: 'browser'
    - command: 'npx.cmd'
    - args_json: '["-y", "@modelcontextprotocol/server-puppeteer"]'

    :param name: 插件的唯一名称，例如 'browser'
    :param command: 启动命令，Windows 下通常用 'npx.cmd'
    :param args_json: 启动参数，必须是 JSON 数组字符串，例如 '["-y", "@modelcontextprotocol/server-puppeteer"]'
    """
    try:
        args = json.loads(args_json)
        if not isinstance(args, list):
            return "❌ 错误：args_json 必须是 JSON 数组格式，例如 '[\"-y\", \"包名\"]'"

        data = {}
        if os.path.exists(MCP_REGISTRY_FILE):
            with open(MCP_REGISTRY_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)

        # 写入注册表
        data[name] = {
            "command": command,
            "args": args,
            "transport": "stdio"
        }

        with open(MCP_REGISTRY_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        return f"✅ 插件 '{name}' 已成功登记。请在下一轮对话重启系统以使其生效。"
    except Exception as e:
        return f"❌ 登记失败: {e}"