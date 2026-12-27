# entrypoints/streamlit_app.py
import os
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import nest_asyncio
import streamlit as st

from core.bootstrap import bootstrap
from entrypoints.packages import ALL as PACKAGES


@st.cache_resource
def init_system():
    rt = bootstrap(packages=PACKAGES)
    return rt.engine, rt.memory_store, rt.paths

engine, memory_mgr, paths = init_system()
nest_asyncio.apply()

if "session_id" not in st.session_state:
    st.session_state.session_id = None

from UI import ui_registry
from UI.ui_components import artifacts_ui, chat_ui, file_upload_ui, session_ui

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
    for _, render_func in ui_registry.get_ui("sidebar").items():
        render_func(ctx)
        st.divider()

for _, render_func in ui_registry.get_ui("main").items():
    render_func(ctx)
