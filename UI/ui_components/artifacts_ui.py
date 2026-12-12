# ui_components/artifacts_ui.py
import streamlit as st
import os
import glob


def render(ctx):
    """展示 outputs 目录下的图片产出"""
    st.sidebar.header("🖼️ 产出预览")

    outputs_dir = os.path.join("workspace", "outputs")
    if not os.path.exists(outputs_dir):
        return

    # 找所有的图片文件
    images = []
    for ext in ('*.png', '*.jpg', '*.jpeg'):
        images.extend(glob.glob(os.path.join(outputs_dir, ext)))

    if not images:
        st.sidebar.info("暂无图片产出。")
        return

    # 按时间倒序，最新的放前面
    images.sort(key=os.path.getmtime, reverse=True)

    # 取最新的 5 张图展示
    for img_path in images[:5]:
        filename = os.path.basename(img_path)
        with st.sidebar.expander(f"📄 {filename}", expanded=True):
            st.image(img_path, use_container_width=True)