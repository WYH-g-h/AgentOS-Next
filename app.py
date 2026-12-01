import streamlit as st
from core.context_manager import context_mgr
from graph import app as agent_app
from langchain_core.messages import HumanMessage, AIMessage,ToolMessage
from core.consolidation_worker import worker
import json
import os
from config import BASE_DIR

# 1. 启动后台巩固工人
worker.start()

# 2. 启动时：从 JSON 恢复历史对话
if "chat_history" not in st.session_state:
    st.session_state.chat_history = context_mgr.load_hot_memory()

# ==========================================
# 1. 页面配置与缓存引擎
# ==========================================
st.set_page_config(page_title="Agent OS", page_icon="🤖", layout="centered")
st.title("🤖 My Agent OS")
st.caption("底层引擎：LangGraph + MCP + 向量记忆")


# 关键：告诉 Streamlit 缓存这个图，不要每次刷新都重启 MCP 子进程
@st.cache_resource
def get_engine():
    return agent_app


engine = get_engine()

# ==========================================
# 2. 侧边栏：展示当前挂载的工具（炫技）
# ==========================================
with st.sidebar:
    st.header("⚙️ 系统工具箱")
    st.markdown("当前系统已加载以下 MCP 工具：")
    st.markdown("""
    - 🌡️ `get_current_time` (热工具)
    - 📝 `save_user_memory` (热工具)
    - 🧠 `recall_user_memory` (热工具)
    - 📖 `read_skill_manual` (热工具)
    - 🔓 `load_cold_tool` (热工具)
    - 📂 以及隐藏的 **冷工具库** (如数学计算)
    """)

    st.divider()
    if st.button("清空聊天记录", use_container_width=True):
        st.session_state.chat_history = []

        # 物理清空热记忆文件
        hot_file = os.path.join(BASE_DIR, "memorys", "hot_memory.json")
        if os.path.exists(hot_file):
            with open(hot_file, 'w', encoding='utf-8') as f:
                json.dump([], f)

        # 顺便清空后台游标，防止它重新读旧数据
        worker_file = os.path.join(BASE_DIR, "memorys", "worker_state.json")
        if os.path.exists(worker_file):
            with open(worker_file, 'w', encoding='utf-8') as f:
                json.dump({"processed_hashes": []}, f)

        st.success("聊天记录已清空！")
        st.rerun()  # 刷新页面

# ==========================================
# 3. 初始化网页状态
# ==========================================
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

# 渲染历史聊天记录
for msg in st.session_state.chat_history:
    if isinstance(msg, HumanMessage):
        with st.chat_message("user"):
            st.write(msg.content)
    elif isinstance(msg, AIMessage):
        with st.chat_message("assistant"):
            st.write(msg.content)

# ==========================================
# 4. 接收用户输入并运行图
# ==========================================
user_query = st.chat_input("请输入......")

if user_query:
    answer_file = os.path.join(BASE_DIR, "workspace", "user_answer.txt")

    # 如果之前的对话里包含了 "[🙋 Agent 向您提问]" 的字样，说明它在等我们
    if st.session_state.chat_history and "[🙋 Agent 向您提问]" in st.session_state.chat_history[-1].content:
        with open(answer_file, 'w', encoding='utf-8') as f:
            f.write(user_query)
        # 同时，把这个回答也加到历史记录里，让 Agent 知道
        st.session_state.chat_history.append(HumanMessage(content=f"（回答Agent的提问）：{user_query}"))
    else:
        # 1. 显示用户输入
        with st.chat_message("user"):
            st.write(user_query)
        st.session_state.chat_history.append(HumanMessage(content=user_query))

    # 2. 运行 Agent 引擎
    with st.chat_message("assistant"):
        with st.spinner("Agent 正在检索记忆并思考..."):
            # 构造初始状态
            inputs = {
                "messages": [HumanMessage(content=user_query)],
                "steps": 0,
                "task_plan": [],
                "current_step": 0
            }
            final_response = ""

            # 使用 stream 实时获取状态，这里我们只提取最终的 AI 回复
            try:
                for event in engine.stream(inputs, stream_mode="values", config={"recursion_limit": 60}):
                    last_msg = event["messages"][-1]

                    # 1. 如果模型直接输出了文本（普通回答）
                    if isinstance(last_msg, AIMessage) and last_msg.content:
                        final_response = last_msg.content

                    # 2. 如果模型调用了 finish_task（提取总结内容）
                    elif isinstance(last_msg, AIMessage) and getattr(last_msg, "tool_calls", []):
                        for tc in last_msg.tool_calls:
                            if tc["name"] == "finish_task":
                                final_response = tc["args"].get("summary", "")

                    # 3. 如果是 ToolMessage（工具执行的返回结果），也可以作为兜底
                    elif isinstance(last_msg, ToolMessage) and last_msg.content:
                        # 如果前面没提取到内容，就用工具的返回结果
                        if not final_response:
                            final_response = last_msg.content

            except Exception as e:
                final_response = f"❌ 引擎运行崩溃: {str(e)}"

            # 3. 显示回复并存入历史
            if not final_response:
                final_response = "（系统没有返回内容，请检查终端是否有报错）"

            st.write(final_response)
            st.session_state.chat_history.append(AIMessage(content=final_response))
            context_mgr.save_hot_memory(st.session_state.chat_history)