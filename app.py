import streamlit as st
import asyncio
import nest_asyncio
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from graph import app as agent_app
from core.memory_manager import memory_mgr
from config import AGENT_CONF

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

# 初始化当前会话
if "session_id" not in st.session_state:
    st.session_state.session_id = None

def build_config():
    """每次要用时现构造，保证 thread_id 和当前 session_id 一致"""
    return {
        "configurable": {"thread_id": st.session_state.session_id},
        "recursion_limit": AGENT_CONF["recursion_limit"],
    }

config = build_config()

# ==========================================
# 2. 侧边栏：会话管理与工具箱
# ==========================================
with st.sidebar:
    st.header("💬 我的对话")

    if st.button("➕ 开启新对话", use_container_width=True):
        st.session_state.session_id = memory_mgr.create_session()
        # 切换会话时，必须清空前端的对话缓存
        st.session_state.chat_history = []
        st.rerun()

    st.divider()

    # 渲染历史会话列表
    sessions = memory_mgr.list_sessions()
    display_sessions = []
    for s in sessions:
        if s["id"] == st.session_state.session_id:
            if len(memory_mgr.load_session_history(s["id"])) > 0:
                display_sessions.append(s)
        else:
            display_sessions.append(s)

    for s in display_sessions:
        if s["id"] == st.session_state.session_id:
            # 当前选中的会话（高亮且不可点击）
            col1, col2 = st.columns([4, 1])
            with col1:
                st.button(f"📍 {s['name']}", key=f"btn_{s['id']}", use_container_width=True, disabled=True)
            with col2:
                if st.button("❌", key=f"del_{s['id']}"):
                    memory_mgr.delete_session(s["id"])
                    st.session_state.session_id = memory_mgr.create_session()
                    st.session_state.chat_history = []
                    st.rerun()
        else:
            # 其他历史会话
            if st.button(s['name'], key=f"btn_{s['id']}", use_container_width=True):
                st.session_state.session_id = s["id"]
                st.session_state.chat_history = memory_mgr.load_session_history(s["id"])
                st.rerun()

    st.divider()
    st.header("⚙️ 原生工具箱")
    st.markdown("""
    - 📂 `fs_read` / `fs_write` (文件读写)
    - 🖥️ `run_shell` (沙箱执行)
    - 🧠 基于 Markdown 树的自主记忆
    """)

# ==========================================
# 3. 初始化并渲染历史记录
# ==========================================
if "chat_history" not in st.session_state:
    st.session_state.chat_history = memory_mgr.load_session_history(st.session_state.session_id)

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
    if not st.session_state.session_id:
        st.session_state.session_id = memory_mgr.create_session()

    config = build_config()
    with st.chat_message("user"):
        st.write(user_query)
    st.session_state.chat_history.append(HumanMessage(content=user_query))

    with st.chat_message("assistant"):
        with st.spinner("Agent 正在思考..."):
            inputs = {"messages": [HumanMessage(content=user_query)], "steps": 0}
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

                if not isinstance(st.session_state.chat_history[-1], AIMessage) or \
                        st.session_state.chat_history[-1].content != final_response:
                    st.session_state.chat_history.append(AIMessage(content=final_response))
                memory_mgr.save_session_history(st.session_state.session_id, st.session_state.chat_history)
                if trace_messages:
                    memory_mgr.save_execution_trace(st.session_state.session_id, trace_messages)

# ==========================================
# 5. 渲染审批面板（独立于输入）
# ==========================================
current_state = engine.get_state(config)

if current_state and current_state.next and "approval" in current_state.next:
    with st.chat_message("assistant"):
        st.warning("⚠️ Agent 请求执行危险操作，已被系统强行拦截！")

        last_msg = None
        for msg in reversed(current_state.values["messages"]):
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", []):
                last_msg = msg
                break

        if last_msg is None:
            st.error("审批状态异常：找不到待审批的工具调用。")
        else:
            with st.chat_message("assistant"):
                st.warning("⚠️ Agent 请求执行危险操作，已被系统强行拦截！")
                for tc in last_msg.tool_calls:
                    if tc["name"] in ["run_shell", "mcp_install_plugin"]:
                        st.code(f"请求执行工具: {tc['name']}\n参数: {tc['args']}", language="json")

                col1, col2 = st.columns(2)

            with col1:
                if st.button("✅ 同意执行", key="approve_btn", use_container_width=True):
                    with st.spinner("执行中..."):
                        resume_result = {"response": "", "all_messages": []}


                        async def resume_agent():
                            try:
                                async for event in engine.astream(None, config=config):
                                    if "messages" not in event or not event["messages"]:
                                        continue

                                    resume_result["all_messages"] = event["messages"]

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
                            memory_mgr.save_session_history(st.session_state.session_id, st.session_state.chat_history)
                            st.success(resume_result["response"])
                    st.rerun()

            with col2:
                if st.button("❌ 拒绝并中止", key="reject_btn", use_container_width=True):
                    # 给所有的 tool_calls 都补上拒绝消息
                    reject_msgs = []
                    for tc in last_msg.tool_calls:
                        reject_msgs.append(ToolMessage(
                            content="❌ 人类拒绝了该高危操作。请直接放弃执行并告知用户。",
                            tool_call_id=tc["id"]
                        ))
                    engine.update_state(config, {"messages": reject_msgs})

                    with st.spinner("处理中..."):
                        reject_result = {"response": "", "all_messages": []}


                        async def resume_reject():
                            try:
                                async for event in engine.astream(None, config=config):
                                    if "messages" not in event or not event["messages"]:
                                        continue

                                    reject_result["all_messages"] = event["messages"]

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
                            memory_mgr.save_session_history(st.session_state.session_id, st.session_state.chat_history)
                            st.info(reject_result["response"])
                    st.rerun()