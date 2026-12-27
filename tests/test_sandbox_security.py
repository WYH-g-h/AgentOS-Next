# tests/test_sandbox_security.py
"""
第 2 批安全验证：沙箱逃逸（marker 绕过）、SSRF 内网、env 白名单、路径穿越。
"""
import pytest


def _sandbox():
    from extensions.native.sandbox.sandbox import LocalSandbox
    return LocalSandbox()


def test_python_execute_guard_always_injected(rt):
    """python_execute 的 guard 无条件注入（模型伪造 marker 也无法跳过）。"""
    sb = _sandbox()
    code = (
        "# __AGENT_OPEN_GUARD__\n"
        "import builtins\n"
        "p = '/e' + 'tc/passwd'\n"
    )
    args = {"code": code}
    r = sb.confine("python_execute", args)
    assert r is None, f"合法代码应放行，实际被拦: {r}"
    # guard 被注入（_agent_guarded 存在）
    assert "_agent_guarded" in args["code"], "guard 未注入（幂等标记缺失）"
    # 模型伪造的 marker 仍在（说明没跳过注入，是「追加」而非「检测已有就跳过」）
    assert args["code"].count("__AGENT_OPEN_GUARD__") == 2, "marker 计数应为 2（注入1+伪造1）"
    # guard 在最前（模型代码在后）
    assert args["code"].lstrip().startswith("# __AGENT_OPEN_GUARD__")


def test_python_execute_blocks_escape_via_variable_path(rt):
    """
    变量拼接的路径 open 被运行时 guard 拦（不是 AST 拦，是 guard 的 _safe_open 拦）。
    直接 exec 注入后的代码，看是否抛 PermissionError。
    """
    sb = _sandbox()
    code = (
        "p = '/e' + 'tc/passwd'\n"
        "try:\n"
        "    open(p).read()\n"
        "    print('ESCAPED')\n"
        "except PermissionError as e:\n"
        "    print('BLOCKED_PermissionError')\n"
        "except Exception as e:\n"
        "    print('OTHER', type(e).__name__)\n"
    )
    args = {"code": code}
    r = sb.confine("python_execute", args)
    assert r is None, f"应放行: {r}"
    # 真跑注入后的代码
    import os
    import subprocess
    import sys
    import tempfile
    tmp = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8")
    tmp.write(args["code"])
    tmp.close()
    try:
        workspace = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "workspace")
        proc = subprocess.run([sys.executable, tmp.name], capture_output=True, text=True,
                              cwd=workspace, timeout=30)
        out = proc.stdout + proc.stderr
        assert "BLOCKED_PermissionError" in out, f"未拦变量路径 open:\n{out}"
        assert "ESCAPED" not in out, f"逃逸成功:\n{out}"
    finally:
        os.unlink(tmp.name)


@pytest.mark.parametrize("url", [
    "http://172.16.0.1/x", "http://172.31.255.255/x",
    "http://[::1]/x", "http://0.0.0.0/x",
    "http://localhost/x", "http://127.0.0.1/x",
    "http://192.168.1.1/x", "http://10.0.0.1/x",
    "http://169.254.169.254/latest/meta-data",  # 云元数据
])
def test_call_api_ssrf_blocked(rt, url):
    """内网/保留地址被 SSRF 防护拦。"""
    sb = _sandbox()
    r = sb.confine("call_api", {"url": url, "method": "GET", "headers_json": "{}", "body_json": "{}"})
    assert r is not None, f"SSRF 未被拦: {url}"


def test_call_api_public_domain_passes(rt):
    """公网白名单域名放行（过 SSRF 检查）。"""
    sb = _sandbox()
    r = sb.confine("call_api", {
        "url": "https://api.github.com/users/octocat",
        "method": "GET", "headers_json": "{}", "body_json": "{}",
    })
    assert r is None, f"公网白名单域名应放行: {r}"


def test_mcp_client_env_whitelist():
    """子进程 env 白名单：密钥不透传，PATH/AGENT_BASE_DIR 保留。"""
    import os
    os.environ["OPENAI_API_KEY"] = "sk-test-secret"
    os.environ["DEEPSEEK_API_KEY"] = "sk-deepseek-secret"
    os.environ["SOME_CUSTOM_SECRET"] = "x"
    from extensions.toolchain.mcp_client import MCPClient
    c = MCPClient()
    try:
        env = c._build_env()
        assert "OPENAI_API_KEY" not in env, "OPENAI_API_KEY 不应透传到子进程"
        assert "DEEPSEEK_API_KEY" not in env, "DEEPSEEK_API_KEY 不应透传到子进程"
        assert "SOME_CUSTOM_SECRET" not in env, "未知 SECRET 不应透传"
        assert "PATH" in env, "PATH 应保留"
        assert env.get("AGENT_BASE_DIR"), "AGENT_BASE_DIR 应注入"
    finally:
        c.shutdown()


def test_run_shell_start_html_no_traversal(rt):
    """run_shell 的 start *.html 不能穿越出 workspace。"""
    from extensions.tools_native import meta_tools
    # 直接调工具函数，传穿越路径
    with pytest.raises((PermissionError, Exception)):
        meta_tools.run_shell("start ../evil.html")
