# plugins/native_plugins/native/memory_store.py
import os
import json
import uuid
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, SystemMessage
from core.native.config import NATIVE_CONF
from core.registry import get
from core.definitions.memory_store import MemoryStoreProtocol


class MemoryStore(MemoryStoreProtocol):
    def __init__(self, workspace):
        self.workspace = workspace
        self.sessions_dir = workspace.sessions_dir
        self.traces_dir = workspace.traces_dir
        self.tokenizer = get("system.tokenizer")
        self._sessions_cache = None
        self._sessions_mtime = -1

    def list_sessions(self) -> list:
        """获取所有会话列表，按修改时间倒序（mtime 指纹缓存）。"""
        try:
            dir_mtime = os.path.getmtime(self.sessions_dir)
        except Exception:
            dir_mtime = 0

        file_mtimes = []
        try:
            for filename in os.listdir(self.sessions_dir):
                if filename.endswith(".json"):
                    fp = os.path.join(self.sessions_dir, filename)
                    try:
                        file_mtimes.append((filename, os.path.getmtime(fp)))
                    except Exception:
                        pass
        except FileNotFoundError:
            pass

        fingerprint = (dir_mtime, tuple(sorted(file_mtimes)))
        if self._sessions_cache is not None and fingerprint == self._sessions_mtime:
            return self._sessions_cache

        sessions = []
        for filename, mtime in file_mtimes:
            filepath = os.path.join(self.sessions_dir, filename)
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    name = data.get("name", "未命名对话")
            except Exception:
                name = "未命名对话"
            sessions.append({
                "id": filename.replace(".json", ""),
                "name": name,
                "mtime": mtime,
            })
        sessions.sort(key=lambda x: x["mtime"], reverse=True)
        self._sessions_cache = sessions
        self._sessions_mtime = fingerprint
        return sessions

    def create_session(self, name="新对话") -> str:
        session_id = str(uuid.uuid4())
        os.makedirs(self.sessions_dir, exist_ok=True)
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        data = {"name": name, "history": []}
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return session_id

    def delete_session(self, session_id: str):
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        if os.path.exists(filepath):
            os.remove(filepath)

        trace_path = os.path.join(self.traces_dir, f"trace_{session_id}.json")
        if os.path.exists(trace_path):
            os.remove(trace_path)

    def load_session_history(self, session_id: str) -> list:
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
        except Exception:
            return []

    def save_session_history(self, session_id: str, messages: list):
        if not messages:
            return

        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        if not os.path.exists(filepath):
            data = {"name": "新对话", "history": []}
        else:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)

        # 按 (user, assistant) 轮次成对分组，只保留进 history 的纯文本消息
        rounds = []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                rounds.append([msg])
            elif isinstance(msg, AIMessage) and msg.content:
                if rounds and isinstance(rounds[-1][0], HumanMessage):
                    rounds[-1].append(msg)
                else:
                    rounds.append([msg])

        budget = NATIVE_CONF["history_token_budget"] // 2
        kept_rounds = []
        used = 0
        for round_msgs in reversed(rounds):
            round_tokens = sum(
                self.tokenizer.count(getattr(m, "content", "") or "")
                for m in round_msgs
            )
            if used + round_tokens > budget:
                break
            kept_rounds.append(round_msgs)
            used += round_tokens
        kept_rounds.reverse()

        kept = []
        for round_msgs in kept_rounds:
            for msg in round_msgs:
                if isinstance(msg, HumanMessage):
                    kept.append({"role": "user", "content": msg.content})
                else:
                    kept.append({"role": "assistant", "content": msg.content})
        data["history"] = kept

        if data.get("name") == "新对话" and kept and kept[0]["role"] == "user":
            data["name"] = kept[0]["content"][:10] + "..."

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def save_execution_trace(self, session_id: str, messages: list):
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
                item["name"] = msg.name

            data.append(item)

        trace_file = os.path.join(self.traces_dir, f"trace_{session_id}.json")
        with open(trace_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)