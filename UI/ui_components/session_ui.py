# UI/ui_components/session_ui.py
import streamlit as st


def render(ctx):
    memory_mgr = ctx["memory_mgr"]
    st.sidebar.header("💬 我的对话")

    if st.sidebar.button("➕ 开启新对话", width="stretch"):
        st.session_state.session_id = None
        st.session_state.chat_history = []
        st.session_state.current_traces = []
        st.session_state.last_status = None
        st.rerun()

    sessions = memory_mgr.list_sessions()
    for s in sessions:
        sid = s["id"]
        cols = st.sidebar.columns([6, 1, 1])
        label = f"📄 {s['name']}"
        if s.get("message_count"):
            label += f"  ({s['message_count']}条)"

        # 点击会话名 → 切换
        if cols[0].button(label, key=f"btn_{sid}", width="stretch"):
            st.session_state.session_id = sid
            st.session_state.chat_history = memory_mgr.load_session_history(sid)
            st.session_state.current_traces = []
            st.session_state.last_status = None
            st.rerun()

        # 重命名
        if cols[1].button("✏️", key=f"ren_{sid}", help="重命名"):
            st.session_state[f"renaming_{sid}"] = True
            st.rerun()

        # 删除
        if cols[2].button("🗑", key=f"del_{sid}", help="删除会话"):
            memory_mgr.delete_session(sid)
            if st.session_state.get("session_id") == sid:
                st.session_state.session_id = None
                st.session_state.chat_history = []
                st.session_state.current_traces = []
                st.session_state.last_status = None
            st.rerun()

        # 重命名输入框（展开）
        if st.session_state.get(f"renaming_{sid}"):
            new_name = st.sidebar.text_input(
                "新名称", value=s["name"], key=f"new_name_{sid}"
            )
            c1, c2 = st.sidebar.columns(2)
            if c1.button("确认", key=f"ok_{sid}"):
                memory_mgr.rename_session(sid, new_name.strip() or s["name"])
                st.session_state[f"renaming_{sid}"] = False
                st.rerun()
            if c2.button("取消", key=f"cancel_{sid}"):
                st.session_state[f"renaming_{sid}"] = False
                st.rerun()