import os
import json
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, SystemMessage
from config import MEMORY_DIR,MEM_USER_DIR


class MemoryManager:
    def __init__(self):
        # 核心文件路径定义
        self.chat_history_file = os.path.join(MEMORY_DIR, "chat_history.json")
        self.execution_trace_file = os.path.join(MEMORY_DIR, "execution_trace.json")
        self._init_basic_files()

    def _init_basic_files(self):
        """物理兜底：只建默认的数据文件，不再管文件夹（文件夹由 config.py 负责）"""
        files_to_init = {
            os.path.join(MEM_USER_DIR, "profile.md"): "# 👤 用户画像\n\n- 暂无记录。\n",
            os.path.join(MEM_USER_DIR, "preferences.md"): "# 🎯 用户偏好\n\n- 暂无记录。\n"
        }
        for filepath, default_content in files_to_init.items():
            if not os.path.exists(filepath):
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(default_content)


    # ==========================================
    # 纯对话流（供大模型和前端使用）
    # ==========================================
    def load_chat_history(self) -> list:
        if not os.path.exists(self.chat_history_file):
            return []
        try:
            with open(self.chat_history_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return [
                    HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"])
                    for m in data
                ]
        except Exception as e:
            print(f"读取对话历史失败: {e}")
            return []

    def save_chat_history(self, messages: list):
        """只保留干净的人类和 AI 问答对"""
        data = []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                data.append({"role": "user", "content": msg.content})
            elif isinstance(msg, AIMessage) and msg.content:
                data.append({"role": "assistant", "content": msg.content})

        # 滑动窗口截断，只保留最近 20 条对话
        data = data[-20:]

        with open(self.chat_history_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    # ==========================================
    # 全量执行轨迹（仅供 Debug）
    # ==========================================
    def save_execution_trace(self, messages: list):
        if not messages:
            return

        data = []
        for msg in messages:
            if isinstance(msg, SystemMessage):
                continue

            item = {
                "role": "user" if isinstance(msg, HumanMessage) else (
                    "assistant" if isinstance(msg, AIMessage) else "tool"),
                "content": getattr(msg, "content", "")
            }
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                item["tool_calls"] = msg.tool_calls
            if isinstance(msg, ToolMessage):
                item["tool_call_id"] = msg.tool_call_id

            data.append(item)

        with open(self.execution_trace_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


# 全局单例
memory_mgr = MemoryManager()