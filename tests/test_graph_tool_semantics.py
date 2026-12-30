# tests/test_graph_tool_semantics.py
"""
工具语义契约（ToolProvider.repeat_signature / is_terminal_tool / extract_finish_summary）
在 graph / engine 里的行为验证。
"""
import asyncio


def test_tool_provider_extract_finish_summary(rt):
    """extract_finish_summary 契约：finish_task 取 args.summary，其他返回空。"""
    from core.definitions import keys
    from core.registry import get
    tp = get(keys.TOOL_PROVIDER)
    assert callable(getattr(tp, "extract_finish_summary", None))
    assert tp.extract_finish_summary({"name": "finish_task", "args": {"summary": "完成"}}) == "完成"
    assert tp.extract_finish_summary({"name": "fs_read", "args": {}}) == ""


def test_engine_extract_finish_summary_fallback(rt):
    """engine 的 _extract_finish_summary：优先契约，finish_task 有 summary。"""
    from core.engine import _extract_finish_summary
    assert _extract_finish_summary({"name": "finish_task", "args": {"summary": "done"}}) == "done"
    assert _extract_finish_summary({"name": "fs_read", "args": {}}) == ""


def test_repeat_signature_rules(rt):
    from core.definitions import keys
    from core.registry import get
    tp = get(keys.TOOL_PROVIDER)
    # call_api：method+host+path，path 不同 → 指纹不同
    s1 = tp.repeat_signature("call_api", {"url": "https://api.github.com/users/octocat", "method": "GET"})
    s2 = tp.repeat_signature("call_api", {"url": "https://api.github.com/users/other", "method": "GET"})
    assert s1 != s2
    assert s1 == "call_api::GET::api.github.com/users/octocat"
    # fs_read：路径不同 → 指纹不同
    assert tp.repeat_signature("fs_read", {"filepath": "a.txt"}) != tp.repeat_signature("fs_read", {"filepath": "b.txt"})
    # run_shell：首段相同 → 指纹相同
    assert tp.repeat_signature("run_shell", {"command": "git status"}) == tp.repeat_signature("run_shell", {"command": "git log"})


def test_is_terminal_tool(rt):
    """is_terminal_tool：finish_task True，其他 False。"""
    from core.definitions import keys
    from core.registry import get
    tp = get(keys.TOOL_PROVIDER)
    assert tp.is_terminal_tool("finish_task") is True
    assert tp.is_terminal_tool("fs_read") is False
    assert tp.is_terminal_tool("run_shell") is False


def test_default_repeat_signature_fallback():
    """内核默认回退（全参数 md5）：相同参数 → 相同指纹，不同 → 不同。"""
    from core.graph import _default_repeat_signature
    s1 = _default_repeat_signature("my_tool", {"a": 1, "b": 2})
    s2 = _default_repeat_signature("my_tool", {"a": 1, "b": 2})
    s3 = _default_repeat_signature("my_tool", {"a": 1, "b": 3})
    assert s1 == s2
    assert s1 != s3
