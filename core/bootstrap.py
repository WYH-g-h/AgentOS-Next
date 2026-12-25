# core/bootstrap.py
"""
统一启动入口。内核 bootstrap：
  - 扫描传入的扩展包
  - 补注册内核默认服务（graph.builder / context.packer，仅缺失时）
  - 构造 Runtime（保留 engine/memory_store/paths/workspace 兼容旧入口）
"""
from core.logger import log
from core.registry import get, scan_and_load, _SERVICES
from core.definitions import keys


class Runtime:
    def __init__(self, engine, memory_store=None, paths=None, workspace=None):
        self.engine = engine
        self.memory_store = memory_store
        self.paths = paths
        self.workspace = workspace


_bootstrapped: Runtime | None = None


def _ensure_defaults():
    """只注册缺失的内核默认服务（扩展已注册则不覆盖）。"""
    if keys.GRAPH_BUILDER not in _SERVICES:
        try:
            from core.native.graph_builder import build_react_graph
            _SERVICES[keys.GRAPH_BUILDER] = build_react_graph
            log.info("🔧 [Bootstrap] 注册内核默认 graph.builder")
        except Exception as e:
            log.warning(f"注册默认 graph.builder 失败: {e}")

    if keys.CONTEXT_PACKER not in _SERVICES:
        try:
            from core.native.context_manager import ContextManager
            _SERVICES[keys.CONTEXT_PACKER] = lambda: ContextManager().pack_for_agent
            log.info("🔧 [Bootstrap] 注册内核默认 context.packer")
        except Exception as e:
            log.warning(f"注册默认 context.packer 失败: {e}")


def bootstrap(packages=("plugins",)) -> Runtime:
    global _bootstrapped
    if _bootstrapped is not None:
        return _bootstrapped

    for pkg in packages:
        scan_and_load(pkg)

    _ensure_defaults()

    from core.engine import AgentEngine
    engine = AgentEngine()

    # 兼容旧入口：若扩展提供 workspace/memory_store/paths，则挂到 Runtime
    workspace = None
    paths = None
    memory_store = None
    try:
        workspace = get(keys.WORKSPACE)
        workspace.init_environment()
    except Exception:
        pass
    try:
        paths = get(keys.PATHS)
    except Exception:
        pass
    try:
        memory_store = get(keys.MEMORY_STORE)
    except Exception:
        pass

    rt = Runtime(engine=engine, memory_store=memory_store, paths=paths, workspace=workspace)
    _bootstrapped = rt
    if paths is not None:
        log.info(f"✅ [Bootstrap] 系统就绪（workspace={paths.workspace_dir}）")
    else:
        log.info("✅ [Bootstrap] 内核就绪（无扩展，仅 engine 可用）")
    return rt


def reset_bootstrap():
    global _bootstrapped
    _bootstrapped = None