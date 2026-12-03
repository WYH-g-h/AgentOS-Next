import streamlit as st
import os
import asyncio
import nest_asyncio
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from graph import app as agent_app
from core.memory_manager import memory_mgr

# 🌟 核心修复：必须在最顶部应用补丁，否则后面的异步循环会直接崩溃
nest_asyncio.apply()

# ==========================================
# 1. 页面配置与缓存引擎
# ==========================================
st.set_page_config(page_title="Agent OS", page_icon="🤖", layout="centered")
st.title("🤖 My Agent OS")
st.caption("底层引擎：LangGraph + MCP + 文件系统记忆")


@st.cache_resource
def get_engine():
    return agent_app


engine = get_engine()

THREAD_ID = "user_1"
config = {"configurable": {"thread_id": THREAD_ID}, "recursion_limit": 60}

# ==========================================
# 2. 侧边栏
# ==========================================
with st.sidebar:
    st.header("⚙️ 原生工具箱")
    st.markdown("当前模型已装载极简原语：")
    st.markdown("""
    - 📂 `fs_read` / `fs_write` (文件读写)
    - 🖥️ `run_shell` (沙箱执行)
    - 🧠 基于 Markdown 树的自主记忆
    """)

    st.divider()
    if st.button("清空当前对话", use_container_width=True):
        st.session_state.chat_history = []
        if os.path.exists(memory_mgr.chat_history_file):
            with open(memory_mgr.chat_history_file, 'w', encoding='utf-8') as f:
                f.write("[]")

        # 🌟 终极杀招：直接掀桌子，把 LangGraph 的记忆彻底干掉！
        try:
            engine.update_state(config, {"messages": []})
        except:
            pass

        st.success("对话和图状态已彻底清空！")
        st.rerun()

# ==========================================
# 3. 初始化并渲染历史记录
# ==========================================
if "chat_history" not in st.session_state:
    st.session_state.chat_history = memory_mgr.load_chat_history()

for msg in st.session_state.chat_history:
    if isinstance(msg, HumanMessage):
        with st.chat_message("user"):
            st.write(msg.content)
    elif isinstance(msg, AIMessage) and msg.content:
        with st.chat_message("assistant"):
            st.write(msg.content)

# ==========================================
# 4. 接收输入并运行图
# ==========================================
user_query = st.chat_input("请输入你的指令...")

if user_query:
    with st.chat_message("user"):
        st.write(user_query)
    # 直接把用户输入追加到历史，不做前端清洗
    st.session_state.chat_history.append(HumanMessage(content=user_query))

    with st.chat_message("assistant"):
        with st.spinner("Agent 正在思考..."):
            # 🌟 直接把全量历史传进去，清洗工作全权交给底层的 ContextManager
            inputs = {"messages": [HumanMessage(content=user_query)], "steps": 0}

            # 使用字典来收集异步结果
            run_result = {"final_response": "", "trace_messages": []}

            async def run_agent():
                try:
                    async for event in engine.astream(inputs, stream_mode="values", config=config):
                        if "messages" not in event or not event["messages"]:
                            continue
                        last_msg = event["messages"][-1]
                        run_result["trace_messages"] = event["messages"]

                        if isinstance(last_msg, AIMessage):
                            if last_msg.content:
                                run_result["final_response"] = last_msg.content
                            elif getattr(last_msg, "tool_calls", []):
                                for tc in last_msg.tool_calls:
                                    if tc["name"] == "finish_task":
                                        run_result["final_response"] = tc["args"].get("summary", "")
                except Exception as e:
                    run_result["final_response"] = f"❌ 引擎运行崩溃: {str(e)}"

            asyncio.run(run_agent())

            final_response = run_result["final_response"]
            trace_messages = run_result["trace_messages"]

            current_state = engine.get_state(config)
            is_interrupted = current_state.next and "approval" in current_state.next

            if not is_interrupted:
                if not final_response:
                    final_response = "（任务执行完毕）"
                st.write(final_response)

                if not isinstance(st.session_state.chat_history[-1], AIMessage) or st.session_state.chat_history[
                    -1].content != final_response:
                    st.session_state.chat_history.append(AIMessage(content=final_response))

                memory_mgr.save_chat_history(st.session_state.chat_history)
                if trace_messages:
                    memory_mgr.save_execution_trace(trace_messages)
# ==========================================
# 5. 渲染审批面板（独立于输入）
# ==========================================
current_state = engine.get_state(config)

if current_state and current_state.next and "approval" in current_state.next:
    with st.chat_message("assistant"):
        st.warning("⚠️ Agent 请求执行危险操作，已被系统强行拦截！")

        last_msg = current_state.values["messages"][-1]
        for tc in last_msg.tool_calls:
            if tc["name"] in ["run_shell", "mcp_install_plugin"]:
                st.code(f"请求执行工具: {tc['name']}\n参数: {tc['args']}", language="json")

        col1, col2 = st.columns(2)

        with col1:
            if st.button("✅ 同意执行", key="approve_btn", use_container_width=True):
                with st.spinner("执行中..."):
                    resume_result = {"response": ""}


                    # 🌟 核心修复：不需要手动 update_state，直接恢复！
                    async def resume_agent():
                        try:
                            async for event in engine.astream(None, config=config):
                                if "messages" not in event or not event["messages"]:
                                    continue
                                last_event_msg = event["messages"][-1]
                                if isinstance(last_event_msg, AIMessage):
                                    if last_event_msg.content:
                                        resume_result["response"] = last_event_msg.content
                                    elif getattr(last_event_msg, "tool_calls", []):
                                        for tc in last_event_msg.tool_calls:
                                            if tc["name"] == "finish_task":
                                                resume_result["response"] = tc["args"].get("summary", "")
                        except Exception as e:
                            print(f"恢复运行时崩溃: {e}")


                    asyncio.run(resume_agent())

                    if resume_result["response"]:
                        st.session_state.chat_history.append(AIMessage(content=resume_result["response"]))
                        memory_mgr.save_chat_history(st.session_state.chat_history)
                        st.success(resume_result["response"])
                st.rerun()

        with col2:
            if st.button("❌ 拒绝并中止", key="reject_btn", use_container_width=True):
                reject_msg = ToolMessage(
                    content="❌ 人类拒绝了该高危操作。请直接放弃执行并告知用户。",
                    tool_call_id=last_msg.tool_calls[0]["id"]
                )
                engine.update_state(config, {"messages": [reject_msg]})

                with st.spinner("处理中..."):
                    reject_result = {"response": ""}


                    async def resume_reject():
                        try:
                            async for event in engine.astream(None, config=config):
                                if "messages" not in event or not event["messages"]:
                                    continue
                                last_event_msg = event["messages"][-1]
                                if isinstance(last_event_msg, AIMessage):
                                    if last_event_msg.content:
                                        reject_result["response"] = last_event_msg.content
                                    elif getattr(last_event_msg, "tool_calls", []):
                                        for tc in last_event_msg.tool_calls:
                                            if tc["name"] == "finish_task":
                                                reject_result["response"] = tc["args"].get("summary", "")
                        except Exception as e:
                            print(f"拒绝恢复时崩溃: {e}")


                    asyncio.run(resume_reject())

                    if reject_result["response"]:
                        st.session_state.chat_history.append(AIMessage(content=reject_result["response"]))
                        memory_mgr.save_chat_history(st.session_state.chat_history)
                        st.info(reject_result["response"])
                st.rerun()