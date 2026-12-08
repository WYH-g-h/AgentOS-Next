import streamlit as st
import asyncio
import nest_asyncio
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from core.registry import scan_and_load, get
from config import AGENT_CONF, DANGEROUS_TOOLS

# 1. 启动微内核
# 1. 先加载基础原生
import plugins
# 2. 再加载外部插件（此时外部如果有同名，会直接顶替掉）
#scan_and_load("plugins.external_plugins")

# 2. 初始化引擎与存储
@st.cache_resource
def init_system():
    workspace = get("system.workspace")
    workspace.init_environment()
    from core.engine import AgentEngine
    return AgentEngine(), get("memory.store")

engine, memory_mgr = init_system()

nest_asyncio.apply()

# ==========================================
# 1. 页面配置
# ==========================================
st.set_page_config(page_title="Agent OS", page_icon="🤖", layout="centered")
st.title("🤖 My Agent OS")
st.caption("底层引擎：LangGraph + MCP + 文件系统记忆")


# 初始化当前会话
if "session_id" not in st.session_state:
    st.session_state.session_id = None

def build_config():
    """每次要用时现构造，保证 thread_id 和当前 session_id 一致"""
    return {
        "configurable": {"thread_id": st.session_state.session_id},
        "recursion_limit": AGENT_CONF["recursion_limit"],
    }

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

    config = engine.get_config(st.session_state.session_id)
    with st.chat_message("user"):
        st.write(user_query)
    st.session_state.chat_history.append(HumanMessage(content=user_query))

    with st.chat_message("assistant"):
        with st.spinner("Agent 正在思考..."):
            async def run():
                # 直接调引擎！
                async for res in engine.chat_stream(st.session_state.session_id, user_query):
                    return res
            res = asyncio.run(run())
            # 如果图挂了，等审批
            current_state = engine.graph.get_state(config)
            is_interrupted = res["status"] == "interrupted" or (current_state.next and "approval" in current_state.next)

            if not is_interrupted:
                st.write(res["response"])
                st.session_state.chat_history.append(AIMessage(content=res["response"]))
                st.rerun()

# ==========================================
# 5. 渲染审批面板（独立于输入）
# ==========================================
if st.session_state.session_id:
    config = engine.get_config(st.session_state.session_id)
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
        else:
            with st.chat_message("assistant"):
                st.warning("⚠️ Agent 请求执行危险操作，已被系统强行拦截！")

                # 渲染具体的危险操作
                for tc in last_msg.tool_calls:
                    if tc["name"] in DANGEROUS_TOOLS:
                        st.code(f"请求执行工具: {tc['name']}\n参数: {tc['args']}", language="json")

                col1, col2 = st.columns(2)

                # 同意执行
                with col1:
                    if st.button("✅ 同意执行", key="approve_btn", use_container_width=True):
                        with st.spinner("执行中..."):
                            async def resume_agent():
                                async for res in engine.resume(st.session_state.session_id):
                                    return res


                            # 调引擎恢复执行
                            res = asyncio.run(resume_agent())

                            if res["response"]:
                                st.session_state.chat_history.append(AIMessage(content=res["response"]))
                                # 注意：因为 graph 走完了，历史已经在 engine 内部存过了
                                st.success(res["response"])
                        st.rerun()

                # 拒绝并中止
                with col2:
                    if st.button("❌ 拒绝并中止", key="reject_btn", use_container_width=True):
                        # 1. 构造拒绝的 ToolMessage
                        reject_msgs = []
                        for tc in last_msg.tool_calls:
                            reject_msgs.append(ToolMessage(
                                content="❌ 人类拒绝了该高危操作。请直接放弃执行并告知用户。",
                                tool_call_id=tc["id"]
                            ))

                        # 2. 强行把拒绝消息注入图中，打断挂起状态
                        engine.graph.update_state(config, {"messages": reject_msgs})

                        # 3. UI 侧同步记录一条系统提示
                        reject_note = AIMessage(content="❌ [系统] 你拒绝了高危操作，Agent 已中止。")
                        st.session_state.chat_history.append(reject_note)

                        # 4. 调引擎恢复执行（这会触发图继续向下走，让大模型接收拒绝消息）
                        with st.spinner("处理中..."):
                            async def resume_reject():
                                async for res in engine.resume(st.session_state.session_id):
                                    return res


                            res = asyncio.run(resume_reject())

                            if res["response"]:
                                st.session_state.chat_history.append(AIMessage(content=res["response"]))
                                st.info(res["response"])
                        st.rerun()