import streamlit as st
import asyncio
import nest_asyncio
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from core.registry import scan_and_load, get

# 1. 启动微内核
scan_and_load("plugins")


# 2. 初始化引擎与存储
@st.cache_resource
def init_system():
    workspace = get("system.workspace")
    workspace.init_environment()
    from engine import AgentEngine
    return AgentEngine(), get("memory.store")


engine, memory_mgr = init_system()

nest_asyncio.apply()

# ==========================================
# 1. 页面配置
# ==========================================
st.set_page_config(page_title="Agent OS", page_icon="🤖", layout="centered")
st.title("🤖 My Agent OS")
st.caption("底层引擎：LangGraph + MCP + 文件系统记忆")

if "session_id" not in st.session_state:
    st.session_state.session_id = None

# ==========================================
# 2. 侧边栏（保持不变）
# ==========================================
with st.sidebar:
    st.header("💬 我的对话")

    if st.button("➕ 开启新对话", use_container_width=True):
        st.session_state.session_id = memory_mgr.create_session()
        st.session_state.chat_history = []
        st.rerun()

    st.divider()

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

    # 🌟 统一用 engine 的配置
    config = engine.get_config(st.session_state.session_id)

    with st.chat_message("user"):
        st.write(user_query)
    st.session_state.chat_history.append(HumanMessage(content=user_query))

    with st.chat_message("assistant"):
        with st.spinner("Agent 正在思考..."):
            async def run():
                async for res in engine.chat_stream(st.session_state.session_id, user_query):
                    return res


            res = asyncio.run(run())

            current_state = engine.graph.get_state(config)
            is_interrupted = res["status"] == "interrupted" or (current_state.next and "approval" in current_state.next)

            if not is_interrupted:
                st.write(res["response"])
                # 🌟 engine 内部已存，UI 只需要显示
                st.session_state.chat_history.append(AIMessage(content=res["response"]))
                st.rerun()

# ==========================================
# 5. 渲染审批面板
# ==========================================
if st.session_state.session_id:
    config = engine.get_config(st.session_state.session_id)
    current_state = engine.graph.get_state(config)

    if current_state and current_state.next and "approval" in current_state.next:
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
                    st.code(f"请求执行工具: {tc['name']}\n参数: {tc['args']}", language="json")

                col1, col2 = st.columns(2)

                # ✅ 同意执行
                with col1:
                    if st.button("✅ 同意执行", key="approve_btn", use_container_width=True):
                        with st.spinner("执行中..."):
                            async def resume_agent():
                                async for res in engine.resume(st.session_state.session_id):
                                    return res


                            res = asyncio.run(resume_agent())

                            if res["response"]:
                                st.session_state.chat_history.append(AIMessage(content=res["response"]))
                                st.success(res["response"])
                        st.rerun()

                # ❌ 拒绝并中止
                with col2:
                    if st.button("❌ 拒绝并中止", key="reject_btn", use_container_width=True):
                        reject_msgs = []
                        for tc in last_msg.tool_calls:
                            reject_msgs.append(ToolMessage(
                                content="❌ 人类拒绝了该高危操作。请直接放弃执行并告知用户。",
                                tool_call_id=tc["id"]
                            ))

                        with st.spinner("处理中..."):
                            async def do_reject():
                                async for res in engine.reject(st.session_state.session_id, reject_msgs):
                                    return res


                            res = asyncio.run(do_reject())

                            if res["response"]:
                                # 🌟 删掉了手动加 reject_note 的假记录，只用 engine 返回的真实回复
                                st.session_state.chat_history.append(AIMessage(content=res["response"]))
                                st.info(res["response"])
                        st.rerun()