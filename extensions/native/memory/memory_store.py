# extensions/native/memory/memory_store.py
import os
import uuid

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from core.definitions.memory_store import MemoryStoreProtocol
from core.definitions.paths import PathServiceProtocol
from core.registry import get
from extensions.native.memory.memory_policy import MemoryPolicy, _content_str
from extensions.native.memory.runtime_db import RuntimeDB


class MemoryStore(MemoryStoreProtocol):
    def __init__(self, workspace):
        self.workspace = workspace
        self.tokenizer = get("system.tokenizer")
        self.db = RuntimeDB(os.path.join(get("system.paths", expect=PathServiceProtocol).runtime_dir, "state.db"))
        self.policy = MemoryPolicy(self.tokenizer)

    def list_sessions(self) -> list:
        return self.db.list_sessions()

    def create_session(self, name="新对话") -> str:
        session_id = str(uuid.uuid4())
        self.db.create_session(session_id, name)
        return session_id

    def delete_session(self, session_id: str):
        self.db.delete_session(session_id)

    def load_session_history(self, session_id: str) -> list:
        items = self.db.load_messages(session_id)
        return [
            HumanMessage(content=m["content"]) if m["role"] == "user"
            else AIMessage(content=m["content"])
            for m in items
        ]

    def rename_session(self, session_id: str, name: str):
        self.db.rename_session(session_id, name)

    def save_session_history(self, session_id: str, messages: list):
        if not messages:
            return

        # 策略：成对裁剪 + 只保留最终回答 + 预算
        rounds = self.policy.build_paired_rounds(messages)
        kept_rounds = self.policy.trim_rounds_by_budget(rounds)
        items = self.policy.flatten_rounds(kept_rounds)

        self.db.create_session(session_id)
        if items and items[0]["role"] == "user" and self.db.get_session_name(session_id) == "新对话":
            self.db.rename_session(session_id, items[0]["content"][:10] + "...")

        self.db.save_messages(session_id, items)

        stats = self.policy.compute_stats(messages)
        self.db.update_stats(session_id, len(items), stats["tool_call_count"], stats["token_total"])

    def save_execution_trace(self, session_id: str, messages: list):
        if not messages:
            return

        items = []
        for msg in messages:
            if isinstance(msg, SystemMessage):
                continue
            item = {
                "role": "user" if isinstance(msg, HumanMessage) else (
                    "assistant" if isinstance(msg, AIMessage) else "tool"),
                "content": _content_str(getattr(msg, "content", "") or ""),
            }
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                item["tool_calls"] = msg.tool_calls
            if isinstance(msg, ToolMessage):
                item["tool_call_id"] = msg.tool_call_id
                item["name"] = getattr(msg, "name", None)
            items.append(item)

        self.db.create_session(session_id)
        self.db.save_traces(session_id, items)

    def load_traces(self, session_id: str) -> list:
        return self.db.load_traces(session_id)
