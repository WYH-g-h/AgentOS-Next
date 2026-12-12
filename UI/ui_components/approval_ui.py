# ui_components/approval_ui.py
import streamlit as st
from langchain_core.messages import AIMessage, ToolMessage


def render(ctx):
    engine = ctx["engine"]
    session_id = st.session_state.get("session_id")

    # 如果没有会话，或者没有引擎，直接跳过
    if not session_id or not engine:
        return

    config = engine.get_config(session_id)
    current_state = engine.graph.get_state(config)

    # 判断当前图是否挂起在审批节点
    if current_state and current_state.next and "approval" in current_state.next:

        # 找到那条包含危险工具调用的 AI 消息
        last_msg = None
        for msg in reversed(current_state.values["messages"]):
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", []):
                last_msg = msg
                break

        if last_msg is None:
            st.error("审批状态异常：找不到待审批的工具调用。")
            return

        with st.chat_message("assistant"):
            st.warning("⚠️ Agent 请求执行危险操作，已被系统强行拦截！")

            # 渲染具体的危险操作
            for tc in last_msg.tool_calls:
                st.code(f"请求执行工具: {tc['name']}\n参数: {tc['args']}", language="json")

            col1, col2 = st.columns(2)

            # ✅ 同意执行
            with col1:
                if st.button("✅ 同意执行", key="approve_btn", use_container_width=True):
                    with st.spinner("执行中..."):
                        async def resume_agent():
                            async for res in engine.resume(session_id):
                                return res

                        import asyncio
                        res = asyncio.run(resume_agent())

                        if res["response"]:
                            st.session_state.chat_history.append(AIMessage(content=res["response"]))
                            st.success(res["response"])
                    st.rerun()

            # ❌ 拒绝并中止
            with col2:
                if st.button("❌ 拒绝并中止", key="reject_btn", use_container_width=True):
                    # 1. 构造拒绝的 ToolMessage
                    reject_msgs = []
                    for tc in last_msg.tool_calls:
                        reject_msgs.append(ToolMessage(
                            content="❌ 人类拒绝了该高危操作。请直接放弃执行并告知用户。",
                            tool_call_id=tc["id"]
                        ))

                    with st.spinner("处理中..."):
                        async def do_reject():
                            async for res in engine.reject(session_id, reject_msgs):
                                return res

                        import asyncio
                        res = asyncio.run(do_reject())

                        if res["response"]:
                            st.session_state.chat_history.append(AIMessage(content=res["response"]))
                            st.info(res["response"])
                    st.rerun()