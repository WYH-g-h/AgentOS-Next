import sys
import json
import importlib
import pkgutil
import inspect
import os

from config import BASE_DIR

# 全局注册表
ALL_TOOLS_REGISTRY = {}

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
    if not properties:
        return {
            "type": "object",
            "properties": {},
            "required": []
        }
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

        for name, func in inspect.getmembers(module, inspect.isfunction):
            # 过滤掉私有函数和外部导入的函数
            if name.startswith("_") or func.__module__ != module_name:
                continue

            tool_meta = {
                'func': func,
                'description': inspect.getdoc(func) or "无描述",
                'parameters': get_parameters_schema(func),
            }

            ALL_TOOLS_REGISTRY[name] = tool_meta

    print(f"[Debug] 本地工具扫描完毕！共发现 {len(ALL_TOOLS_REGISTRY)} 个本地工具。",
          file=sys.stderr)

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
            args = request.get('args', {}).get('kwargs', request.get('args', {}))

            if action == 'list_tools':
                # 只返回当前处于 activated 状态的工具
                tool_list = [
                    {
                        'name': name,
                        'description': des['description'],
                        'parameters': des.get('parameters', {})
                    }
                    for name, des in ALL_TOOLS_REGISTRY.items()
                ]
                response = {'status': 'success', 'tools': tool_list}

            elif action == 'call_tool':
                if tool_name in ALL_TOOLS_REGISTRY:
                    tool_meta = ALL_TOOLS_REGISTRY[tool_name]
                    func = tool_meta['func']
                    # 执行函数
                    if "kwargs" in args and len(args) == 1:
                        args = args["kwargs"]
                    if "kwargs" in args:
                        del args["kwargs"]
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
