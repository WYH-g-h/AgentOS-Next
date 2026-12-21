# app.py
import streamlit as st
import nest_asyncio
from core.bootstrap import bootstrap

st.set_page_config(page_title="Agent OS", page_icon="🤖", layout="centered")


@st.cache_resource
def init_system():
    rt = bootstrap()
    return rt.engine, rt.memory_store, rt.paths


engine, memory_mgr, paths = init_system()
nest_asyncio.apply()

if "session_id" not in st.session_state:
    st.session_state.session_id = None

from UI import ui_registry
from UI.ui_components import artifacts_ui, file_upload_ui, chat_ui, session_ui

ui_registry.register_ui("sidebar", "session", session_ui.render)
ui_registry.register_ui("sidebar", "file_upload", file_upload_ui.render)
ui_registry.register_ui("main", "chat", chat_ui.render)
ui_registry.register_ui("sidebar", "artifacts", artifacts_ui.render)


st.title("🤖 My Agent OS")
st.caption("底层引擎：LangGraph + MCP + 文件系统记忆")

ctx = {
    "engine": engine,
    "memory_mgr": memory_mgr,
    "session_id": st.session_state.session_id,
    "paths": paths,
}

with st.sidebar:
    for name, render_func in ui_registry.get_ui("sidebar").items():
        render_func(ctx)
        st.divider()

for name, render_func in ui_registry.get_ui("main").items():
    render_func(ctx)