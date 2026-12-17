# UI/ui_components/approval_ui.py
import streamlit as st
import asyncio
from langchain_core.messages import AIMessage


def render(ctx):
    engine = ctx["engine"]
    session_id = st.session_state.get("session_id")

    if not session_id or not engine:
        return

    pending = engine.get_pending_approval(session_id)
    if not pending:
        return

    with st.chat_message("assistant"):
        st.warning("⚠️ Agent 请求执行危险操作，已被系统强行拦截！")
        if pending.get("reason"):
            st.caption(f"命中规则：{pending['reason']}")

        for tc in pending["pending_tools"]:
            st.code(f"请求执行工具: {tc['name']}\n参数: {tc['args']}", language="json")

        col1, col2 = st.columns(2)

        with col1:
            if st.button("✅ 同意执行", key="approve_btn", use_container_width=True):
                with st.spinner("执行中..."):
                    res = asyncio.run(engine.resume(session_id))
                    if res.get("response"):
                        st.session_state.chat_history.append(AIMessage(content=res["response"]))
                        st.success(res["response"])
                    st.session_state.last_status = res.get("status")
                st.rerun()

        with col2:
            if st.button("❌ 拒绝并中止", key="reject_btn", use_container_width=True):
                with st.spinner("处理中..."):
                    res = asyncio.run(engine.reject(session_id))
                    if res.get("response"):
                        st.session_state.chat_history.append(AIMessage(content=res["response"]))
                        st.info(res["response"])
                    st.session_state.last_status = res.get("status")
                st.rerun()