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
        if st.sidebar.button(f"📄 {s['name']}", key=f"btn_{s['id']}", width="stretch"):
            st.session_state.session_id = s["id"]
            st.session_state.chat_history = memory_mgr.load_session_history(s["id"])
            st.session_state.current_traces = []
            st.session_state.last_status = None
            st.rerun()