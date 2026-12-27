# tests/conftest.py
"""
pytest 全局 fixture。

注意：bootstrap() 是进程级单例（_bootstrapped 全局），
所以这里用 session 级 fixture 只 bootstrap 一次。
每个测试文件需要「干净状态」时，自己处理（或 call reset_bootstrap()）。
"""
import os
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import pytest


@pytest.fixture(scope="session", autouse=True)
def _bootstrap_session():
    """
    整个测试会话 bootstrap 一次（加载全部扩展）。
    autouse + session：所有测试共享一个已初始化的 registry。
    """
    # 确保只 bootstrap 一次
    from core.bootstrap import _bootstrapped, bootstrap
    from entrypoints.packages import ALL as PACKAGES
    if _bootstrapped is None:
        bootstrap(packages=PACKAGES)
    yield


@pytest.fixture(scope="session")
def rt(_bootstrap_session):
    """已初始化的 Runtime（engine/memory_store/paths/workspace）。"""
    from core.bootstrap import bootstrap
    from entrypoints.packages import ALL as PACKAGES
    return bootstrap(packages=PACKAGES)
