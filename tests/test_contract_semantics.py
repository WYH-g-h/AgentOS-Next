# tests/test_contract_semantics.py
"""
第 3 批验证：契约语义层。
- ToolProvider.repeat_signature / is_terminal_tool
- LLMProvider.extract_reasoning
- 内核 graph 不硬编码工具名
"""
import inspect


def test_tool_provider_semantic_methods(rt):
    from core.definitions import keys
    from core.registry import get
    tp = get(keys.TOOL_PROVIDER)
    assert callable(getattr(tp, "repeat_signature", None))
    assert callable(getattr(tp, "is_terminal_tool", None))
    assert tp.repeat_signature("call_api", {"url": "https://api.github.com/users/octocat", "method": "GET"}) \
        == "call_api::GET::api.github.com/users/octocat"
    assert tp.repeat_signature("fs_read", {"filepath": "a.txt"}) == "fs_read::a.txt"
    assert tp.repeat_signature("run_shell", {"command": "git status -s"}) == "run_shell::git"
    assert tp.is_terminal_tool("finish_task") is True
    assert tp.is_terminal_tool("fs_read") is False


def test_llm_provider_extract_reasoning(rt):
    from langchain_core.messages import AIMessage

    from core.definitions import keys
    from core.registry import get
    llm_p = get(keys.LLM_PROVIDER)
    assert callable(getattr(llm_p, "extract_reasoning", None))
    assert llm_p.extract_reasoning(AIMessage(content="hi", additional_kwargs={"reasoning_content": "A"})) == "A"
    assert llm_p.extract_reasoning(AIMessage(content="hi", response_metadata={"reasoning_content": "B"})) == "B"
    assert llm_p.extract_reasoning(AIMessage(content="hi")) is None


def test_graph_no_hardcoded_tool_names():
    import core.graph as g
    assert not hasattr(g, "_structural_sig"), "_structural_sig 应从内核图移除"
    src = inspect.getsource(g)
    for name in ("call_api", "fs_write", "run_shell", "python_execute"):
        assert name not in src, f"graph.py 仍硬编码工具名 '{name}'"


def test_engine_uses_extract_reasoning():
    import core.engine as e
    src = inspect.getsource(e)
    assert "extract_reasoning" in src, "engine 应调 llm_provider.extract_reasoning"


def test_memory_store_protocol_semantics_documented():
    """MemoryStoreProtocol 应有语义 docstring（裂痕 4 修复）。"""
    from core.definitions.memory_store import MemoryStoreProtocol
    doc = MemoryStoreProtocol.__doc__ or ""
    assert "load_session_history" in doc, "Protocol 应说明 load_session_history 语义"
    assert "save_session_history" in doc, "Protocol 应说明 save_session_history 语义"
