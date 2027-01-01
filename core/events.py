# core/events.py
"""
统一事件协议：engine 生产、UI/CLI/API 消费共用。
避免三处各自硬编码事件名和 data 格式。
"""
import json

# 事件名常量
TOOL_CALL = "tool_call"
TOOL_RESULT = "tool_result"
TEXT_DONE = "text_done"
META = "meta"
TEXT = "text"
END = "end"
ERROR = "error"
REASONING = "reasoning"
APPROVAL_REQUIRED = "approval_required"


def format_sse(chunk: dict) -> dict:
    """
    把 engine.stream_trace 的 chunk 转成 SSE 事件 dict。
    所有事件的 data 统一为 JSON 字符串（message 也包成 {"text": ...}）。
    """
    ev = chunk.get("event", "message")
    data = chunk.get("data", {})

    if ev == TEXT:
        # 统一成 JSON，前端按 event 类型 parse 即可
        payload = json.dumps({"text": data.get("text", "")}, ensure_ascii=False)
        return {"event": "message", "data": payload}

    if ev == END:
        return {"event": END, "data": json.dumps({"status": "done"}, ensure_ascii=False)}

    if ev == ERROR:
        return {"event": ERROR, "data": json.dumps({"error": str(data)}, ensure_ascii=False)}

    # tool_call / tool_result / text_done / meta 等：data 本身就是 dict
    return {"event": ev, "data": json.dumps(data, ensure_ascii=False)}
