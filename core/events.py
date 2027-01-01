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
APPROVAL_REQUIRED = "approval_required"   # 新增：图挂起，需人工审批


def format_sse(chunk: dict) -> dict:
    ev = chunk.get("event", "message")
    data = chunk.get("data", {})

    if ev == TEXT:
        payload = json.dumps({"text": data.get("text", "")}, ensure_ascii=False)
        return {"event": "message", "data": payload}

    if ev == END:
        # END 的 data 可能是 {"status": "done"} 或 {"status": "interrupted"}
        status = data.get("status", "done") if isinstance(data, dict) else "done"
        return {"event": END, "data": json.dumps({"status": status}, ensure_ascii=False)}

    if ev == ERROR:
        return {"event": ERROR, "data": json.dumps({"error": str(data)}, ensure_ascii=False)}

    return {"event": ev, "data": json.dumps(data, ensure_ascii=False)}
