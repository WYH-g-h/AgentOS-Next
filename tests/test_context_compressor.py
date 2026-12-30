# tests/test_context_compressor.py
"""
上下文压缩器（ContextCompressor）行为验证：
- 未超阈值返回原消息（不压缩）
- 超阈值压缩（低优先级 ToolMessage 头尾+结构摘要）
- 保护区（最近 N 轮）保留
- env 覆盖阈值生效
"""
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


def _make_long_history(n_rounds: int = 8):
    """构造 n 轮对话：每轮 user → AI(tool_calls) → Tool(长输出) → AI(回答)。"""
    msgs = []
    for i in range(n_rounds):
        msgs.append(HumanMessage(content=f"第 {i} 轮：读文件 {i}.txt"))
        msgs.append(AIMessage(content="", tool_calls=[
            {"name": "fs_read", "args": {"filepath": f"{i}.txt"}, "id": f"call_{i}"}
        ]))
        # 长工具输出（> SHORT_LIMIT=4000）
        long_out = f"文件 {i} 内容:\n" + ("数据行 xyz " * 800)
        msgs.append(ToolMessage(content=long_out, tool_call_id=f"call_{i}", name="fs_read"))
        msgs.append(AIMessage(content=f"文件 {i} 读完了，共很长"))
    return msgs


def test_compress_noop_when_under_soft_limit(rt):
    """未超 soft_limit → 返回原消息（不压缩）。"""
    from core.config import get_config
    from core.registry import get
    comp = get("context.compressor")
    # 设一个很大的 soft_limit
    import os
    old = os.environ.get("AGENT_COMPRESS_SOFT_LIMIT")
    try:
        os.environ["AGENT_COMPRESS_SOFT_LIMIT"] = "999999999"
        msgs = [HumanMessage(content="hi"), AIMessage(content="hello")]
        out = comp.compress(msgs)
        assert out == msgs, "未超阈值应原样返回"
    finally:
        if old is None:
            os.environ.pop("AGENT_COMPRESS_SOFT_LIMIT", None)
        else:
            os.environ["AGENT_COMPRESS_SOFT_LIMIT"] = old


def test_compress_compresses_long_tool_output(rt):
    """超阈值 → 长 ToolMessage 被压缩（头尾 + 结构摘要）。"""
    import os

    from core.registry import get
    comp = get("context.compressor")
    old_soft = os.environ.get("AGENT_COMPRESS_SOFT_LIMIT")
    old_hard = os.environ.get("AGENT_COMPRESS_HARD_LIMIT")
    try:
        # 设一个小阈值触发压缩
        os.environ["AGENT_COMPRESS_SOFT_LIMIT"] = "2000"
        os.environ["AGENT_COMPRESS_HARD_LIMIT"] = "3000"
        msgs = _make_long_history(n_rounds=6)
        out = comp.compress(msgs)
        # 压缩后总 token 应小于原（或至少不等）
        assert out is not msgs, "应压缩（返回新列表）"
        # 保护区（最近几轮）仍在：最后一条 HumanMessage 的内容应还在
        human_contents = [m.content for m in out if isinstance(m, HumanMessage)]
        assert any("第 5 轮" in c for c in human_contents), "最近一轮 user 应保留（保护区）"
    finally:
        for k, v in (("AGENT_COMPRESS_SOFT_LIMIT", old_soft), ("AGENT_COMPRESS_HARD_LIMIT", old_hard)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_compress_protects_recent_rounds(rt):
    """保护区：最近 N 轮（keep_recent_rounds）的 user/assistant 保留。"""
    import os

    from core.registry import get
    comp = get("context.compressor")
    old_soft = os.environ.get("AGENT_COMPRESS_SOFT_LIMIT")
    old_hard = os.environ.get("AGENT_COMPRESS_HARD_LIMIT")
    try:
        os.environ["AGENT_COMPRESS_SOFT_LIMIT"] = "1500"
        os.environ["AGENT_COMPRESS_HARD_LIMIT"] = "2000"
        msgs = _make_long_history(n_rounds=8)
        out = comp.compress(msgs)
        # 最近一轮（第 7 轮）的 user 消息应在
        human_contents = [m.content for m in out if isinstance(m, HumanMessage)]
        assert any("第 7 轮" in c for c in human_contents), "最后一轮 user 应在保护区"
    finally:
        for k, v in (("AGENT_COMPRESS_SOFT_LIMIT", old_soft), ("AGENT_COMPRESS_HARD_LIMIT", old_hard)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_compress_keeps_high_priority_messages(rt):
    """高优先级（【决策】标记）整条保留。"""
    import os

    from core.registry import get
    comp = get("context.compressor")
    old_soft = os.environ.get("AGENT_COMPRESS_SOFT_LIMIT")
    old_hard = os.environ.get("AGENT_COMPRESS_HARD_LIMIT")
    try:
        os.environ["AGENT_COMPRESS_SOFT_LIMIT"] = "1500"
        os.environ["AGENT_COMPRESS_HARD_LIMIT"] = "2000"
        msgs = [
            HumanMessage(content="任务"),
            AIMessage(content="【决策】必须用方案 A"),
            AIMessage(content="", tool_calls=[{"name": "fs_read", "args": {"filepath": "x"}, "id": "c1"}]),
            ToolMessage(content="长输出" * 1000, tool_call_id="c1", name="fs_read"),
            HumanMessage(content="继续"),
            AIMessage(content="好"),
        ]
        out = comp.compress(msgs)
        # 【决策】消息应保留（高优先级）
        assert any("【决策】" in getattr(m, "content", "") for m in out), "高优先级决策消息应保留"
    finally:
        for k, v in (("AGENT_COMPRESS_SOFT_LIMIT", old_soft), ("AGENT_COMPRESS_HARD_LIMIT", old_hard)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
