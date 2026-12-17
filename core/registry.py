"""
极简服务注册表（微内核）。核心只做两件事：认领键（register）和按键取实例（get）。
"""
import importlib
import pkgutil
import sys
import os
import inspect
import threading

from core.logger import log
from core.native.paths import PathService


_SERVICES = {}
_INSTANCES = {}
ALL_TOOLS_REGISTRY = {}
_has_scanned = False
_get_lock = threading.RLock()
_HOOKS = {}

# 扫描
def scan_and_load(package_name: str):
    """通用扫描引擎：遍历包内所有模块，触发装饰器。"""
    # 确保项目根目录在环境变量中
    try:
        PathService().ensure_sys_path()
    except Exception as e:
        print(f"❌ 无法定位项目根目录: {e}", file=sys.stderr)
        return

    try:
        package = importlib.import_module(package_name)
    except ImportError:
        _root = PathService().base_dir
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
def service(key: str, override: bool = False):
    """
    装饰器：将函数或类自动注册为该键的工厂。
    :param override: 默认 False。如果为 True，则允许覆盖已存在的同名服务。
    """

    def decorator(factory):
        if key in _SERVICES:
            if override:
                _SERVICES[key] = factory
                log.info(f"🔄 [Registry] 服务 '{key}' 已被新插件显式覆盖。")
            else:
                log.warning(f"🛡️ [Registry] 拦截覆盖：服务 '{key}' 已存在。如需覆盖请设置 override=True。")
        else:
            _SERVICES[key] = factory
            log.info(f"🔌 [Registry] 已加载服务: {key}")

        return factory

    return decorator

def hook(event_name: str, hook_id: str = None, override: bool = False):
    """
    装饰器：注册生命周期钩子
    :param event_name: 事件名（如 before_tool, after_llm）
    :param hook_id: 钩子的唯一标识（默认用函数名），用于覆盖
    :param override: 是否允许覆盖同名的钩子
    """
    def decorator(func):
        # 默认用函数名作为 hook_id
        _hook_id = hook_id or func.__name__

        if event_name not in _HOOKS:
            _HOOKS[event_name] = {}

        if _hook_id in _HOOKS[event_name] and not override:
            log.warning(f"🛡️ [Registry] 拦截覆盖：钩子 '{event_name}:{_hook_id}' 已存在。如需覆盖请设置 override=True。")
            return func

        _HOOKS[event_name][_hook_id] = func
        log.info(f"🪝 [Registry] 已挂载钩子: {event_name} -> {_hook_id}")
        return func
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


async def trigger_hook(event_name: str, *args, **kwargs):
    """
    触发钩子。支持拦截返回（若返回非 None 字符串，则阻断流程）。
    """
    if event_name in _HOOKS:
        import inspect
        for _hook_id, func in _HOOKS[event_name].items():
            if inspect.iscoroutinefunction(func):
                res = await func(*args, **kwargs)
            else:
                res = func(*args, **kwargs)

            # 只要有任何一个钩子返回了拦截信息，立即中断并返回
            if res is not None:
                return res
    return None

# 获取服务实例
def get(key: str):
    if key in _INSTANCES:
        return _INSTANCES[key]

    with _get_lock:  # 🌟 加锁保证线程安全
        # 双重检查（防止在等锁的时候，别的线程已经初始化完了）
        if key in _INSTANCES:
            return _INSTANCES[key]

        factory = _SERVICES.get(key)
        if factory is None:
            raise KeyError(f"❌ [Registry] 尝试获取未注册的服务: {key}")

        instance = factory()
        _INSTANCES[key] = instance
        return instance
