# UI/ui_components/artifacts_ui.py
import streamlit as st
import os
import glob


def render(ctx):
    """展示 outputs 目录下的图片产出"""
    st.sidebar.header("🖼️ 产出预览")

    paths = ctx.get("paths")
    outputs_dir = paths.outputs_dir if paths else os.path.join("workspace", "outputs")
    if not os.path.exists(outputs_dir):
        return

    images = []
    for ext in ('*.png', '*.jpg', '*.jpeg'):
        images.extend(glob.glob(os.path.join(outputs_dir, ext)))

    if not images:
        st.sidebar.info("暂无图片产出。")
        return

    images.sort(key=os.path.getmtime, reverse=True)
    for img_path in images[:5]:
        filename = os.path.basename(img_path)
        with st.sidebar.expander(f"📄 {filename}", expanded=True):
            st.image(img_path, use_container_width=True)