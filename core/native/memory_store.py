import os
import json
import uuid
import tiktoken
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, SystemMessage
from core.native.config import NATIVE_CONF


class MemoryStore:
    # 会话管理 (Session Management)
    def __init__(self,workspace):
        self.workspace = workspace
        self.sessions_dir = workspace.sessions_dir
        self.traces_dir = workspace.traces_dir

        tokenizer_path = self.workspace.paths.tokenizer_file
        if os.path.exists(tokenizer_path):
            from tiktoken.load import load_tiktoken_bpe
            self.encoding = tiktoken.Encoding(
                name="cl100k_base",
                pat_str=r"""'s|'t|'re|'ve|'m|'ll|'d| ?\p{L}+| ?\p{N}+| ?[^\s\p{L}\p{N}]+|\s+(?!\S)|\s+""",
                mergeable_ranks=load_tiktoken_bpe(tokenizer_path),
                special_tokens={"<|endoftext|>": 100257}
            )
        else:
            self.encoding = tiktoken.get_encoding('cl100k_base')

    def list_sessions(self) -> list:
        """获取所有会话列表，按修改时间倒序"""
        sessions = []
        for filename in os.listdir(self.sessions_dir):
            if filename.endswith(".json"):
                filepath = os.path.join(self.sessions_dir, filename)
                mtime = os.path.getmtime(filepath)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                        name = data.get("name", "未命名对话")
                except:
                    name = "未命名对话"

                sessions.append({
                    "id": filename.replace(".json", ""),
                    "name": name,
                    "mtime": mtime
                })
        sessions.sort(key=lambda x: x["mtime"], reverse=True)
        return sessions

    def create_session(self, name="新对话") -> str:
        """创建一个新会话，返回它的 UUID"""
        session_id = str(uuid.uuid4())
        os.makedirs(self.sessions_dir, exist_ok=True)
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        data = {"name": name, "history": []}
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return session_id

    def delete_session(self, session_id: str):
        """删除会话及对应的轨迹文件"""
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        if os.path.exists(filepath):
            os.remove(filepath)

        trace_path = os.path.join(self.traces_dir, f"trace_{session_id}.json")
        if os.path.exists(trace_path):
            os.remove(trace_path)

    def load_session_history(self, session_id: str) -> list:
        """读取指定会话的纯文本历史"""
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        if not os.path.exists(filepath):
            return []
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return [
                    HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"])
                    for m in data.get("history", [])
                ]
        except:
            return []

    def save_session_history(self, session_id: str, messages: list):
        """保存指定会话的纯文本历史"""
        if not messages:
            return

        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        # 如果文件不存在（第一次发消息），才真正初始化 JSON 结构
        if not os.path.exists(filepath):
            data = {"name": "新对话", "history": []}
        else:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)

        history = []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                history.append({"role": "user", "content": msg.content})
            elif isinstance(msg, AIMessage) and msg.content:
                # 兜底过滤：模型复读的扁平化工具文本，不能当正常 assistant 回答落盘
                if isinstance(msg.content, str) and msg.content.lstrip().startswith("[调用工具 "):
                    continue
                history.append({"role": "assistant", "content": msg.content})

        # 按 token 预算从后往前保留（budget 取 NATIVE_CONF 的一半给会话存档）
        budget = NATIVE_CONF["history_token_budget"] // 2
        kept = []
        used = 0
        for item in reversed(history):
            t = len(self.encoding.encode(item["content"]))
            if used + t > budget:
                break
            kept.append(item)
            used += t
        kept.reverse()
        data["history"] = kept

        if data.get("name") == "新对话" and kept and kept[0]["role"] == "user":
            data["name"] = kept[0]["content"][:10] + "..."

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        # ==========================================
        # 轨迹调试管理 (Execution Trace)
        # ==========================================

    def save_execution_trace(self, session_id: str, messages: list):
        """保存指定会话的全量执行轨迹（用于 Debug）"""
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

        trace_file = os.path.join(self.traces_dir, f"trace_{session_id}.json")
        with open(trace_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

