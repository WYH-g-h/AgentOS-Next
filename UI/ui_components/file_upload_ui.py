# UI/ui_components/file_upload_ui.py
import streamlit as st
import os


def render(ctx):
    st.sidebar.header("📁 文件上传")
    uploaded_files = st.sidebar.file_uploader("拖拽文件到 Agent 工作区", accept_multiple_files=True)
    if uploaded_files:
        paths = ctx.get("paths")
        save_dir = paths.outputs_dir if paths else os.path.join("workspace", "outputs")
        os.makedirs(save_dir, exist_ok=True)
        for f in uploaded_files:
            with open(os.path.join(save_dir, f.name), "wb") as wf:
                wf.write(f.getbuffer())
        st.sidebar.success(f"✅ 成功上传 {len(uploaded_files)} 个文件")