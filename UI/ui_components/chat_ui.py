# UI/ui_components/chat_ui.py
import streamlit as st
import asyncio
from langchain_core.messages import HumanMessage, AIMessage
from UI.ui_components import trace_ui

_chat_loop = asyncio.new_event_loop()
asyncio.set_event_loop(_chat_loop)

def render(ctx):
    engine = ctx["engine"]
    memory_mgr = ctx["memory_mgr"]

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "last_status" not in st.session_state:
        st.session_state.last_status = None

    # 1. 渲染历史记录
    for msg in st.session_state.chat_history:
        with st.chat_message("user" if isinstance(msg, HumanMessage) else "assistant"):
            st.write(msg.content)

    # 图片上传（多模态输入，需模型支持 vision）
    uploaded = st.file_uploader(
        "附加图片（可选，需模型支持 vision）",
        type=["png", "jpg", "jpeg", "webp"],
        key="chat_img_upload",
    )
    chat_images = []
    if uploaded is not None:
        import base64
        b64 = base64.b64encode(uploaded.getvalue()).decode()
        chat_images.append(f"data:{uploaded.type};base64,{b64}")

    # 2. 底部输入框
    user_query = st.chat_input("请输入你的指令...")

    if user_query:
        if not st.session_state.get("session_id"):
            st.session_state.session_id = memory_mgr.create_session()
            st.session_state.chat_history = []
            st.session_state.current_traces = []
            st.session_state.last_status = None

        with st.chat_message("user"):
            st.write(user_query)
        st.session_state.chat_history.append(HumanMessage(content=user_query))

        with st.chat_message("assistant"):
            status_placeholder = st.empty()   # 当前进度（思考中 / 调工具 / 结果）
            answer_placeholder = st.empty()   # 最终回答

            status_placeholder.markdown("⏳ 思考中...")

            full_text = ""
            traces = []
            status = "done"

            async def run():
                nonlocal full_text, traces, status
                async for chunk in engine.stream_trace(
                        st.session_state.session_id, user_query, images=chat_images or None
                ):
                    ev = chunk.get("event")
                    data = chunk.get("data", {})

                    if ev == "tool_call":
                        traces.append({
                            "type": "tool_call", "time": data.get("time", ""),
                            "name": data.get("name", ""), "args": data.get("args", {}),
                            "desc": data.get("desc", "")
                        })
                        status_placeholder.markdown(
                            f"🎯 调用工具 `{data.get('name')}`，参数 `{data.get('args')}`..."
                        )
                    elif ev == "tool_result":
                        traces.append({
                            "type": "tool_result", "time": data.get("time", ""),
                            "desc": data.get("desc", "⚙️ 工具执行完毕"),
                            "preview": data.get("preview", "")
                        })
                        status_placeholder.markdown(
                            f"⚙️ 工具执行完毕：{(data.get('preview') or '')[:120]}"
                        )
                    elif ev == "text_done":
                        traces.append({
                            "type": "text", "time": data.get("time", ""),
                            "desc": data.get("desc", "💬 模型直接回答")
                        })
                        status_placeholder.markdown("💬 正在组织回答...")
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

            _chat_loop.run_until_complete(run())

            status_placeholder.empty()  # 清掉进度提示

            if full_text:
                answer_placeholder.markdown(full_text)
                st.session_state.chat_history.append(AIMessage(content=full_text))
            else:
                answer_placeholder.empty()

            st.session_state.current_traces = traces
            st.session_state.last_status = status

            if traces:
                with st.expander("🕵️ 查看 Agent 内部思考与执行轨迹", expanded=False):
                    trace_ui.render_trace(traces)

            if status == "error":
                st.error("❌ 执行出错，请看上方提示或日志。")