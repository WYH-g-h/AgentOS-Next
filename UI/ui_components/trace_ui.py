# UI/ui_components/trace_ui.py
import streamlit as st


def render_trace(traces):
    """渲染执行轨迹时间线"""
    if not traces:
        return

    st.markdown("### 📊 本次执行轨迹")
    for t in traces:
        if t["type"] == "tool_call":
            st.info(f"**[{t['time']}]** 🎯 **{t['desc']}**\n\n参数: `{t['args']}`")
        elif t["type"] == "tool_result":
            st.success(f"**[{t['time']}]** {t['desc']}\n\n> {t['preview']}")
        elif t["type"] == "text":
            st.write(f"**[{t['time']}]** {t['desc']}")
        elif t.get("type") == "reasoning":
            st.caption(f"**[{t.get('time','')}]** 🧠 {t.get('content','')[:500]}")