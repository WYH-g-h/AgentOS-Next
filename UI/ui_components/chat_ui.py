# ui_components/chat_ui.py
import streamlit as st
import asyncio
from langchain_core.messages import HumanMessage, AIMessage
from ui.ui_components import trace_ui


def render(ctx):
    engine = ctx["engine"]
    memory_mgr = ctx["memory_mgr"]

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    # 1. 渲染历史记录
    for msg in st.session_state.chat_history:
        with st.chat_message("user" if isinstance(msg, HumanMessage) else "assistant"):
            st.write(msg.content)

    # 2. 底部输入框
    user_query = st.chat_input("请输入你的指令...")

    if user_query:
        # 懒加载：真正发送消息时才创建会话
        if not st.session_state.get("session_id"):
            st.session_state.session_id = memory_mgr.create_session()

        with st.chat_message("user"):
            st.write(user_query)
        st.session_state.chat_history.append(HumanMessage(content=user_query))

        with st.chat_message("assistant"):
            # 用一个占位符实现动态打字机
            placeholder = st.empty()
            full_text = ""

            def stream_runner():
                async def run():
                    # 🌟 必须声明 nonlocal，才能修改外层的 full_text
                    nonlocal full_text

                    # 调用引擎的流式方法（带轨迹收集）
                    gen = await engine.chat_stream_with_trace(st.session_state.session_id, user_query)

                    async for chunk in gen:
                        if "meta" in chunk:
                            # 接收轨迹信息
                            st.session_state.current_traces = chunk["meta"]["traces"]
                        elif "text" in chunk:
                            # 接收文字并渲染（加上闪烁光标）
                            full_text += chunk["text"]
                            placeholder.markdown(full_text + "▌")

                asyncio.run(run())
                placeholder.markdown(full_text)  # 结束后去掉光标
                return full_text

            # 阻塞执行，直到流式输出完成
            final_text = stream_runner()

            # 3. 将 AI 回复存入本地历史
            if final_text:
                st.session_state.chat_history.append(AIMessage(content=final_text))

            # 4. 渲染轨迹折叠面板
            if st.session_state.get("current_traces"):
                with st.expander("🕵️ 查看 Agent 内部思考与执行轨迹", expanded=False):
                    trace_ui.render_trace(st.session_state.current_traces)

            # 5. 如果触发了安全审批挂起，给个 UI 提示
            if final_text and "安全审批" in final_text:
                st.info("👇 请向下滚动查看审批面板。")