# core/bootstrap.py
"""
统一启动入口：所有前端/入口（Streamlit / FastAPI / CLI / future desktop）
都调 bootstrap()，保证启动逻辑单点。
"""
from core.logger import log


class Runtime:
    def __init__(self, engine, memory_store, paths, workspace):
        self.engine = engine
        self.memory_store = memory_store
        self.paths = paths
        self.workspace = workspace


_bootstrapped: Runtime | None = None


def bootstrap(packages=("plugins",)) -> Runtime:
    """
        packages 里的包会被递归扫描（pkgutil.walk_packages），
        所以 "plugins" 能覆盖 plugins.native_plugins / plugins.external_plugins
        下的所有模块。
    """
    global _bootstrapped
    if _bootstrapped is not None:
        return _bootstrapped

    from core.registry import scan_and_load, get

    for pkg in packages:
        scan_and_load(pkg)

    workspace = get("system.workspace")
    workspace.init_environment()

    from core.engine import AgentEngine
    rt = Runtime(
        engine=AgentEngine(),
        memory_store=get("memory.store"),
        paths=get("system.paths"),
        workspace=workspace,
    )
    _bootstrapped = rt
    log.info(f"✅ [Bootstrap] 系统就绪（workspace={rt.paths.workspace_dir}）")
    return rt


def reset_bootstrap():
    """测试用：清全局单例（正常运行时不用）。"""
    global _bootstrapped
    _bootstrapped = None