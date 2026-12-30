# tests/test_events.py
"""
core/events.py 的 SSE 事件格式化验证。
"""
import json


def test_format_sse_text():
    from core import events as ev
    out = ev.format_sse({"event": ev.TEXT, "data": {"text": "你好"}})
    assert out["event"] == "message"
    assert json.loads(out["data"]) == {"text": "你好"}


def test_format_sse_end():
    from core import events as ev
    out = ev.format_sse({"event": ev.END, "data": {}})
    assert out["event"] == ev.END
    assert json.loads(out["data"]) == {"status": "done"}


def test_format_sse_error():
    from core import events as ev
    out = ev.format_sse({"event": ev.ERROR, "data": "boom"})
    assert out["event"] == ev.ERROR
    assert "boom" in json.loads(out["data"])["error"]


def test_format_sse_tool_call():
    from core import events as ev
    out = ev.format_sse({"event": ev.TOOL_CALL, "data": {"name": "fs_read", "args": {"filepath": "a"}}})
    assert out["event"] == ev.TOOL_CALL
    assert json.loads(out["data"])["name"] == "fs_read"


def test_format_sse_meta():
    from core import events as ev
    out = ev.format_sse({"event": ev.META, "data": {"status": "done", "traces": []}})
    assert out["event"] == ev.META
    assert json.loads(out["data"])["status"] == "done"


def test_event_constants_exist():
    """事件名常量齐全（防拼写/删漏）。"""
    from core import events as ev
    for name in ("TOOL_CALL", "TOOL_RESULT", "TEXT_DONE", "META", "TEXT", "END", "ERROR", "REASONING"):
        assert hasattr(ev, name), f"events 缺常量 {name}"
