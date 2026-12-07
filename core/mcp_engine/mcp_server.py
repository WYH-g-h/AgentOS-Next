import sys
import json
import inspect
import os
from core.registry import scan_and_load,ALL_TOOLS_REGISTRY


def main():
    # 1. 启动时发现所有工具
    scan_and_load('mcp_servers')
    print("MCP Server 已启动，等待指令...", file=sys.stderr)
    # 🌟 加一句调试，看看子进程到底扫到了几个
    print(f"[Debug] 工具扫描完毕！共发现 {len(ALL_TOOLS_REGISTRY)} 个本地工具。", file=sys.stderr)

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
            if not isinstance(args, dict):
                args = {}

            if action == 'list_tools':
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
