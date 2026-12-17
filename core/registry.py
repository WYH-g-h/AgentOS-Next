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


class Events:
    """钩子事件名常量，避免魔法字符串拼错静默失效。"""
    BEFORE_LLM = "before_llm"
    AFTER_LLM = "after_llm"
    BEFORE_TOOL = "before_tool"
    AFTER_TOOL = "after_tool"
    ON_TOOL_ERROR = "on_tool_error"
    ON_APPROVAL_REQUIRED = "on_approval_required"
    ON_APPROVAL_APPROVED = "on_approval_approved"
    ON_APPROVAL_REJECTED = "on_approval_rejected"


# 扫描
def scan_and_load(package_name: str):
    """通用扫描引擎：遍历包内所有模块，触发装饰器。"""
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
    :param event_name: 事件名（建议用 Events 常量）
    :param hook_id: 钩子的唯一标识（默认用函数名），用于覆盖
    :param override: 是否允许覆盖同名的钩子
    """
    def decorator(func):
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


async def trigger_hook(event_name: str, *args, collect: bool = False, **kwargs):
    """
    触发钩子。

    :param collect: False（默认）= 拦截语义：遇到第一个非 None 返回值立即返回，用于 before_tool 等。
                    True = 通知语义：跑完所有 hook，返回非 None 结果列表，用于 after_tool / on_approval_* 等。
    单个 hook 抛异常时记录日志并继续，不阻断主流程。
    """
    if event_name not in _HOOKS:
        return [] if collect else None

    results = []
    for _hook_id, func in _HOOKS[event_name].items():
        try:
            if inspect.iscoroutinefunction(func):
                res = await func(*args, **kwargs)
            else:
                res = func(*args, **kwargs)
        except Exception as e:
            log.error(f"❌ [Hook] {event_name}:{_hook_id} 执行异常: {e}")
            continue

        if res is not None:
            if not collect:
                return res
            results.append(res)

    return results if collect else None


# 获取服务实例
def get(key: str):
    if key in _INSTANCES:
        return _INSTANCES[key]

    with _get_lock:
        if key in _INSTANCES:
            return _INSTANCES[key]

        factory = _SERVICES.get(key)
        if factory is None:
            raise KeyError(f"❌ [Registry] 尝试获取未注册的服务: {key}")

        instance = factory()
        _INSTANCES[key] = instance
        return instance