"""
极简服务注册表（微内核）。核心只做两件事：认领键（register）和按键取实例（get）。
"""
import importlib
import pkgutil
import sys
import os
import inspect

_SERVICES = {}
_INSTANCES = {}
ALL_TOOLS_REGISTRY = {}
_has_scanned = False

# 扫描
def scan_and_load(package_name: str):
    """通用扫描引擎：遍历包内所有模块，触发装饰器。"""
    # 确保项目根目录在环境变量中
    _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if _root not in sys.path:
        sys.path.insert(0, _root)

    try:
        package = importlib.import_module(package_name)
    except ImportError:
        print(f"❌ 找不到包: {package_name}，请检查路径: {_root}", file=sys.stderr)
        return

    # 强制导入 plugins 包内的所有子模块
    for _, module_name, is_pkg in pkgutil.walk_packages(package.__path__, package_name + "."):
        if is_pkg:
            continue
        try:
            importlib.import_module(module_name)
        except Exception as e:
            print(f"❌ 导入/装载 {module_name} 失败: {e}", file=sys.stderr)


# 装饰器
def service(key: str):
    """装饰器：将函数或类自动注册为该键的工厂"""
    def decorator(factory):
        _SERVICES[key] = factory
        return factory
    return decorator

def tool(func):
    """MCP 工具装饰器"""
    sig = inspect.signature(func)
    properties = {}
    required = []
    for name, param in sig.parameters.items():
        param_type = "string"
        if param.annotation != inspect.Parameter.empty:
            type_map = {int: "integer", float: "number", bool: "boolean", str: "string"}
            param_type = type_map.get(param.annotation, "string")
        prop_info = {"type": param_type, "description": f"参数 {name}"}
        if param.default != inspect.Parameter.empty:
            prop_info['default'] = param.default
        else:
            required.append(name)
        properties[name] = prop_info

    ALL_TOOLS_REGISTRY[func.__name__] = {
        'func': func,
        'description': inspect.getdoc(func) or "无描述",
        'parameters': {
            "type": "object",
            "properties": properties,
            "required": required
        }
    }
    return func

# 获取服务实例
def get(key: str):
    """按键获取服务实例。"""
    if key in _INSTANCES:
        return _INSTANCES[key]

    factory = _SERVICES.get(key)
    if factory is None:
        raise KeyError(f"❌ [Registry] 尝试获取未注册的服务: {key}")

    instance = factory()
    _INSTANCES[key] = instance
    return instance
