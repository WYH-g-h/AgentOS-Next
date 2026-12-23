# plugins/native_plugins/context_hooks.py
from core.registry import hook, get, Events
from core.logger import log


@hook(Events.BEFORE_LLM, hook_id="context_compressor")
def context_compress_hook(state: dict, **kwargs):
    try:
        compressor = get("context.compressor")
        messages = state.get("messages", [])
        if not messages:
            return None

        # 找当前 query（最后一条 HumanMessage）
        query = ""
        for m in reversed(messages):
            if m.__class__.__name__ == "HumanMessage":
                query = getattr(m, "content", "") or ""
                break

        new_messages = compressor.compress(messages, query=query)
        if new_messages is not messages and len(new_messages) != len(messages):
            state["messages"] = new_messages
        elif new_messages is not messages:
            # 内容变了但长度没变（如 ToolMessage 被压缩）
            state["messages"] = new_messages
    except Exception as e:
        log.warning(f"  -> ⚠️ [压缩钩子] 执行失败，跳过: {e}")
    return None