# UI/ui_components/chat_ui.py
import streamlit as st
import asyncio
from langchain_core.messages import HumanMessage, AIMessage
from UI.ui_components import trace_ui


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
            placeholder = st.empty()
            full_text = ""
            traces = []
            status = "done"

            async def run():
                nonlocal full_text, traces, status
                async for chunk in engine.stream_trace(st.session_state.session_id, user_query):
                    if "meta" in chunk:
                        traces = chunk["meta"].get("traces", [])
                        status = chunk["meta"].get("status", "done")
                    elif "text" in chunk:
                        for ch in chunk["text"]:
                            full_text += ch
                            placeholder.markdown(full_text + "▌")
                            await asyncio.sleep(0.015)

            asyncio.run(run())

            if full_text:
                placeholder.markdown(full_text)
                st.session_state.chat_history.append(AIMessage(content=full_text))
            else:
                # interrupted：清掉空占位，审批面板会接管
                placeholder.empty()

            st.session_state.current_traces = traces
            st.session_state.last_status = status

            if traces:
                with st.expander("🕵️ 查看 Agent 内部思考与执行轨迹", expanded=False):
                    trace_ui.render_trace(traces)

            if status == "interrupted":
                st.info("👇 请向下滚动查看审批面板。")