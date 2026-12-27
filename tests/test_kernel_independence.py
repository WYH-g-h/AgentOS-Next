# tests/test_kernel_independence.py
"""
第 1 批验证：内核纯度。
- core/ 不 import extensions/
- bootstrap(packages=()) 裸跑可构造 Runtime（仅 engine）
"""
import os
import subprocess
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_core_does_not_import_extensions():
    """
    静态扫描 core/ 下所有 .py，不应出现 `from extensions` 或 `import extensions`。
    用子进程 + python -X importtime 更准确，但静态扫描已足够锁住「源码层面无 import」。
    """
    core_dir = os.path.join(_PROJECT_ROOT, "core")
    offending = []
    for root, _, files in os.walk(core_dir):
        for fname in files:
            if not fname.endswith(".py"):
                continue
            path = os.path.join(root, fname)
            with open(path, encoding="utf-8") as f:
                for lineno, line in enumerate(f, 1):
                    stripped = line.strip()
                    # 跳过注释
                    if stripped.startswith("#"):
                        continue
                    if ("from extensions" in line) or ("import extensions" in line):
                        offending.append(f"{os.path.relpath(path, _PROJECT_ROOT)}:{lineno}: {stripped}")
    assert not offending, "内核不应 import 扩展:\n" + "\n".join(offending)


def test_bootstrap_bare_runs():
    """
    裸跑：bootstrap(packages=()) 仅构造 Runtime（engine），不加载任何扩展。
    子进程跑，避免污染当前进程的 registry 单例。
    """
    code = (
        "from core.bootstrap import bootstrap\n"
        "rt = bootstrap(packages=())\n"
        "assert rt.engine is not None, 'engine 应为 AgentEngine 实例'\n"
        "print('BARE_OK', type(rt.engine).__name__)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True,
        cwd=_PROJECT_ROOT,
        timeout=60,
    )
    assert proc.returncode == 0, f"裸跑失败:\nstdout={proc.stdout}\nstderr={proc.stderr}"
    assert "BARE_OK AgentEngine" in proc.stdout, f"未看到 BARE_OK:\n{proc.stdout}"


def test_bare_run_no_extensions_imported():
    """裸跑子进程里，sys.modules 不应含 extensions.* 模块（内核默认服务除外）。"""
    code = (
        "import sys\n"
        "from core.bootstrap import bootstrap\n"
        "rt = bootstrap(packages=())\n"
        "exts = [m for m in sys.modules if m.startswith('extensions.')]\n"
        "print('EXT_COUNT', len(exts))\n"
        "print('EXTS', exts[:10])\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True,
        cwd=_PROJECT_ROOT,
        timeout=60,
    )
    assert proc.returncode == 0, f"失败:\n{proc.stderr}"
    # 裸跑不应加载任何 extensions.*
    assert "EXT_COUNT 0" in proc.stdout, f"裸跑仍加载了扩展:\n{proc.stdout}"
