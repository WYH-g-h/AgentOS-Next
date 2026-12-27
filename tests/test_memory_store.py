# tests/test_memory_store.py
"""
MemoryStore 成对裁剪语义验证：
save_session_history 只保留 (user, assistant) 最终回答，不保留 ToolMessage/工具调用细节。
"""
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


def _make_messages():
    """构造一条含工具调用的消息序列：user → AI(tool_calls) → Tool → AI(最终回答)。"""
    return [
        HumanMessage(content="帮我读 a.txt"),
        AIMessage(content="", tool_calls=[{"name": "fs_read", "args": {"filepath": "a.txt"}, "id": "call_1"}]),
        ToolMessage(content="文件内容: hello", tool_call_id="call_1", name="fs_read"),
        AIMessage(content="文件内容是 hello"),
    ]


def test_save_session_history_keeps_only_final_answers(rt):
    from core.registry import get
    ms = get("memory.store")
    sid = ms.create_session("test-session")   # 返回新生成的 sid
    try:
        ms.save_session_history(sid, _make_messages())
        loaded = ms.load_session_history(sid)
        assert len(loaded) == 2, f"应保留 2 条（user+assistant），实际 {len(loaded)}: {[type(m).__name__ for m in loaded]}"
        assert isinstance(loaded[0], HumanMessage)
        assert isinstance(loaded[1], AIMessage)
        assert loaded[0].content == "帮我读 a.txt"
        assert loaded[1].content == "文件内容是 hello"
    finally:
        ms.delete_session(sid)


def test_save_execution_trace_keeps_tool_calls(rt):
    """save_execution_trace 保留完整轨迹（含 tool_calls/ToolMessage），与 session_history 语义不同。"""
    from core.registry import get
    ms = get("memory.store")
    sid = ms.create_session("test-trace")
    try:
        ms.save_execution_trace(sid, _make_messages())
        traces = ms.load_traces(sid)
        roles = [t.get("role") for t in traces]
        assert "tool" in roles, f"轨迹应含 tool 角色: {roles}"
        has_tc = any(t.get("tool_calls") for t in traces)
        assert has_tc, f"轨迹应保留 tool_calls: {traces}"
    finally:
        ms.delete_session(sid)
