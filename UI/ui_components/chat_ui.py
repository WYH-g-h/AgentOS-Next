# UI/ui_components/chat_ui.py
import streamlit as st
import asyncio
import base64
from langchain_core.messages import HumanMessage, AIMessage
from UI.ui_components import trace_ui

_chat_loop = asyncio.new_event_loop()
asyncio.set_event_loop(_chat_loop)

# 审批选项 → (decision, scope, 标签)
_APPROVAL_OPTIONS = [
    ("allow", "once", "✅ 同意本次"),
    ("allow", "always", "✅✅ 以后都同意"),
    ("allow", "never_ask", "✅🔇 不再询问（同意）"),
    ("deny", "once", "❌ 拒绝本次"),
    ("deny", "always", "❌❌ 以后都拒绝"),
    ("deny", "never_ask", "❌🔇 不再询问（拒绝）"),
]


def _consume_stream(engine, session_id, query=None, images=None, resume=None):
    """
    跑一次 stream_trace，收集 traces/pending/full_text/status。
    返回 (full_text, traces, pending_items, status)。
    """
    full_text = ""
    traces = []
    pending = []
    status = "done"

    async def run():
        nonlocal full_text, traces, pending, status
        async for chunk in engine.stream_trace(
                session_id, query, images=images, resume=resume
        ):
            ev = chunk.get("event")
            data = chunk.get("data", {})
            if ev == "tool_call":
                traces.append({
                    "type": "tool_call", "time": data.get("time", ""),
                    "name": data.get("name", ""), "args": data.get("args", {}),
                    "desc": data.get("desc", "")
                })
            elif ev == "tool_result":
                traces.append({
                    "type": "tool_result", "time": data.get("time", ""),
                    "desc": data.get("desc", "⚙️ 工具执行完毕"),
                    "preview": data.get("preview", "")
                })
            elif ev == "text_done":
                traces.append({
                    "type": "text", "time": data.get("time", ""),
                    "desc": data.get("desc", "💬 模型直接回答")
                })
            elif ev == "meta":
                traces = data.get("traces", traces)
                status = data.get("status", "done")
            elif ev == "text":
                full_text = data.get("text", "")
            elif ev == "reasoning":
                traces.append({
                    "type": "reasoning", "time": data.get("time", ""),
                    "content": data.get("content", "")
                })
            elif ev == "approval_required":
                # 图挂起：收集待审批
                payload = data if isinstance(data, dict) else {}
                pending = payload.get("items", [])
                status = "interrupted"

    _chat_loop.run_until_complete(run())
    return full_text, traces, pending, status


def _render_approvals(engine, session_id, pending, status_placeholder, answer_placeholder):
    """
    渲染审批 UI（每个 pending 一个区块 + 6 个按钮）。
    用户点按钮 → decide → resume → 继续流。
    """
    if not pending:
        return

    from extensions.native.system.approval_manager import ApprovalManager
    am = ApprovalManager()

    st.warning("⏳ 需要人工审批（以下工具调用被沙箱拦截）：")
    for item in pending:
        aid = item.get("approval_id")
        tool = item.get("tool", "")
        args = item.get("args", {})
        reason = item.get("reason", "")

        st.markdown(f"**审批 #{aid}** — `{tool}`")
        st.caption(f"参数: `{args}`")
        st.caption(f"原因: {reason}")

        cols = st.columns(3)
        clicked = None
        for i, (decision, scope, label) in enumerate(_APPROVAL_OPTIONS):
            c = cols[i % 3]
            key = f"approve_{aid}_{i}_{session_id}"
            if c.button(label, key=key, width="stretch"):
                clicked = (decision, scope)
        if clicked:
            decision, scope = clicked
            ok = am.decide(aid, decision, scope)
            if ok:
                st.success(f"已审批 #{aid}: {decision}/{scope}，恢复执行...")
                # resume：继续跑流
                status_placeholder.markdown("▶️ 恢复执行中...")
                full_text, traces, pending2, status = _consume_stream(
                    engine, session_id, resume={"approval_id": aid}
                )
                status_placeholder.empty()
                if full_text:
                    answer_placeholder.markdown(full_text)
                    st.session_state.chat_history.append(AIMessage(content=full_text))
                st.session_state.current_traces = traces
                st.session_state.last_status = status
                if pending2:
                    # 还有待审批 → 继续渲染
                    st.session_state.pending_approvals = pending2
                else:
                    st.session_state.pending_approvals = []
                st.session_state.approval_resumed = True
                st.rerun()   # 重新渲染（审批 UI 消失/或新 pending）
            else:
                st.error(f"审批 #{aid} 失败（不存在？）")
        st.divider()


def render(ctx):
    engine = ctx["engine"]
    memory_mgr = ctx["memory_mgr"]

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "last_status" not in st.session_state:
        st.session_state.last_status = None
    if "pending_approvals" not in st.session_state:
        st.session_state.pending_approvals = []

    # 1. 渲染历史记录
    for msg in st.session_state.chat_history:
        with st.chat_message("user" if isinstance(msg, HumanMessage) else "assistant"):
            st.write(msg.content)

    # 图片上传
    uploaded = st.file_uploader(
        "附加图片（可选，需模型支持 vision）",
        type=["png", "jpg", "jpeg", "webp"],
        key="chat_img_upload",
    )
    chat_images = []
    if uploaded is not None:
        b64 = base64.b64encode(uploaded.getvalue()).decode()
        chat_images.append(f"data:{uploaded.type};base64,{b64}")

    # 2. 如果有待审批 → 渲染审批 UI（不显示输入框，或显示但先处理审批）
    status_placeholder = st.empty()
    answer_placeholder = st.empty()
    if st.session_state.pending_approvals:
        _render_approvals(engine, st.session_state.session_id, st.session_state.pending_approvals,
                          status_placeholder, answer_placeholder)

    # 3. 底部输入框
    user_query = st.chat_input("请输入你的指令...")

    if user_query:
        if not st.session_state.get("session_id"):
            st.session_state.session_id = memory_mgr.create_session()
            st.session_state.chat_history = []
            st.session_state.current_traces = []
            st.session_state.last_status = None
            st.session_state.pending_approvals = []

        with st.chat_message("user"):
            st.write(user_query)
        st.session_state.chat_history.append(HumanMessage(content=user_query))

        with st.chat_message("assistant"):
            status_placeholder.markdown("⏳ 思考中...")

            full_text, traces, pending, status = _consume_stream(
                engine, st.session_state.session_id, query=user_query, images=chat_images or None
            )

            status_placeholder.empty()
            if full_text:
                answer_placeholder.markdown(full_text)
                st.session_state.chat_history.append(AIMessage(content=full_text))
            else:
                answer_placeholder.empty()

            st.session_state.current_traces = traces
            st.session_state.last_status = status
            st.session_state.pending_approvals = pending

            if traces:
                with st.expander("🕵️ 查看 Agent 内部思考与执行轨迹", expanded=False):
                    trace_ui.render_trace(traces)

            if status == "error":
                st.error("❌ 执行出错，请看上方提示或日志。")
            if status == "interrupted" and pending:
                st.rerun()   # 触发 rerender，显示审批 UI