import sys
import json
import importlib
import pkgutil
import inspect
import os

from config import BASE_DIR

# 全局注册表
ALL_TOOLS_REGISTRY = {}
HOT_TOOLS = {}

def get_parameters_schema(func):
    """通过 inspect 自动提取函数参数并映射为 JSON Schema"""
    sig = inspect.signature(func)
    properties = {}
    required = []
    for name, param in sig.parameters.items():
        param_type = "string"  # 默认类型
        if param.annotation != inspect.Parameter.empty:
            type_map = {int: "integer", float: "number", bool: "boolean", str: "string"}
            param_type = type_map.get(param.annotation, "string")
        # 提取 docstring 里的参数说明（简易版，通过解析 Args: 部分）
        prop_info={"type": param_type, "description": f"参数 {name}"}
        if param.default !=inspect.Parameter.empty:
            prop_info['default']=param.default
        else:
            required.append(name)
        properties[name] = prop_info
    return {
        "type": "object",
        "properties": properties,
        "required": required
    }

def discover_tools(package_name='mcp_servers'):
    """动态扫描包内所有文件，根据目录区分冷热，自动注册"""
    try:
        package = importlib.import_module(package_name)
    except ImportError:
        print(f"找不到包: {package_name}", file=sys.stderr)
        return

    # 递归遍历包下的所有模块
    for _, module_name, is_pkg in pkgutil.walk_packages(package.__path__, package_name + "."):
        if is_pkg:
            continue
        try:
            module = importlib.import_module(module_name)
        except Exception as e:
            print(f"导入模块 {module_name} 失败: {e}", file=sys.stderr)
            continue

        # 根据路径判断是冷还是热
        is_hot = ".hot." in module_name or module_name.endswith(".hot")

        for name, func in inspect.getmembers(module, inspect.isfunction):
            # 过滤掉私有函数和外部导入的函数
            if name.startswith("_") or func.__module__ != module_name:
                continue

            tool_meta = {
                'func': func,
                'description': inspect.getdoc(func) or "无描述",
                'parameters': get_parameters_schema(func),
                'is_hot': is_hot,
                'activated': is_hot  # 热工具默认激活，冷工具默认未激活
            }

            ALL_TOOLS_REGISTRY[name] = tool_meta
            if is_hot:
                HOT_TOOLS[name] = tool_meta

    print(f"[Debug] 本地工具扫描完毕！共发现 {len(ALL_TOOLS_REGISTRY)} 个本地工具，其中热工具 {len(HOT_TOOLS)} 个。",
          file=sys.stderr)


import difflib
def load_cold_tool(tool_name: str) -> str:
    """
    【系统工具】按需动态加载冷工具。
    当现有工具无法满足需求时，先调用此工具将冷工具加载到您的上下文。加载后请在下一轮对话中调用新工具。
    如果不确定工具名，可以传入关键词进行模糊搜索。
    """
    tool_name = tool_name.strip()
    if tool_name in ALL_TOOLS_REGISTRY:
        tool_meta = ALL_TOOLS_REGISTRY[tool_name]
        if tool_meta['is_hot']:
            return f"工具 '{tool_name}' 已经是热工具，无需加载，直接调用即可。说明：{tool_meta['description']}"
        if tool_meta.get('activated'):
            return f"工具 '{tool_name}' 已经被激活过了，不需要重复加载。"
        tool_meta['activated'] = True
        return f"✅ 工具 '{tool_name}' 已成功挂载。说明：{tool_meta['description']}"
    available_tools = [
        name for name, meta in ALL_TOOLS_REGISTRY.items()
        if not meta.get('activated')
    ]
    close_matches = difflib.get_close_matches(tool_name, available_tools, n=3, cutoff=0.5)
    keyword_matches = [name for name in available_tools if
                       tool_name.lower() in name.lower() and name not in close_matches]
    suggestions = close_matches + keyword_matches[:3]
    if suggestions:
        suggestion_str = ", ".join([f"'{s}'" for s in suggestions])
        return f"❌ 找不到名为 '{tool_name}' 的工具。但找到了相似的冷工具：{suggestion_str}。请重新调用此工具并传入正确的名称。"
    return f"❌ 系统中不存在名为 '{tool_name}' 的工具，且未找到任何相似项。请检查您是否记错了工具名称。"


# 注册系统工具本身
ALL_TOOLS_REGISTRY['load_cold_tool'] = {
    'func': load_cold_tool,
    'description': inspect.getdoc(load_cold_tool),
    'parameters': {
        'type': 'object',
        'properties': {
            'tool_name': {
                'type': 'string',
                 'description': '要激活的冷工具名称'
            }
        },
        'required': ['tool_name']
    },
    'is_hot': True,
    'activated': True
}
HOT_TOOLS['load_cold_tool'] = ALL_TOOLS_REGISTRY['load_cold_tool']


def main():
    # 1. 启动时发现所有工具
    discover_tools()
    print("MCP Server 已启动，等待指令...", file=sys.stderr)

    # 2. 主循环
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            request = json.loads(line)
            action = request.get('action')
            tool_name = request.get('tool')
            args = request.get('args', {})

            if action == 'list_tools':
                # 只返回当前处于 activated 状态的工具
                tool_list = [
                    {
                        'name': name,
                        'description': des['description'],
                        'parameters': des.get('parameters', {})
                    }
                    for name, des in ALL_TOOLS_REGISTRY.items()
                    if des.get('activated', False)  # 过滤
                ]
                response = {'status': 'success', 'tools': tool_list}

            elif action == 'list_cold_tools':
                cold_tools = [
                    {'name': name, 'description': des['description']}
                    for name, des in ALL_TOOLS_REGISTRY.items()
                    if not des.get('activated', False) and not des.get('is_hot', False)
                ]
                response = {'status': 'success', 'tools': cold_tools}

            elif action == 'call_tool':
                if tool_name in ALL_TOOLS_REGISTRY:
                    tool_meta = ALL_TOOLS_REGISTRY[tool_name]
                    # 安全检查：如果调用了未激活的冷工具，自动激活它并提示
                    if not tool_meta.get('activated', False):
                        response = {"status": "error",
                                    "result": f"工具 {tool_name} 尚未加载，请先调用 load_cold_tool 加载它。"}
                    else:
                        func = tool_meta['func']
                        # 执行函数
                        try:
                            result = func(**args)
                            response = {"status": "success", "result": str(result)}
                        except TypeError as e:
                            response = {"status": "error", "result": f"参数错误，请检查输入: {e}"}
                        except Exception as e:
                            response = {"status": "error", "result": f"工具执行报错: {e}"}
                else:
                    response = {"status": "error", "result": f"找不到工具: {tool_name}"}
            else:
                response = {"status": "error", "result": f"未知的动作: {action}"}

            # 输出结果
            print(json.dumps(response, ensure_ascii=False))
            sys.stdout.flush()

        except json.JSONDecodeError:
            print(json.dumps({"status": "error", "result": "JSON 格式错误"}), flush=True)
        except Exception as e:
            print(json.dumps({"status": "error", "result": f"执行出错: {str(e)}"}), flush=True)


if __name__ == '__main__':
    main()
