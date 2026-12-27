# extensions/native/memory/memory_store.py
import os
import uuid

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from core.config import get_config
from core.definitions.memory_store import MemoryStoreProtocol
from core.definitions.paths import PathServiceProtocol
from core.registry import get
from extensions.native.memory.runtime_db import RuntimeDB


def _content_str(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(
            b.get("text", "") for b in c
            if isinstance(b, dict) and b.get("type") == "text"
        )
    return str(c or "")


class MemoryStore(MemoryStoreProtocol):
    def __init__(self, workspace):
        self.workspace = workspace
        self.tokenizer = get("system.tokenizer")
        self.db = RuntimeDB(os.path.join(get("system.paths", expect=PathServiceProtocol).runtime_dir, "state.db"))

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

        rounds = []

        def _append_assistant(text: str):
            if not text:
                return
            if rounds and rounds[-1][0]["role"] == "user":
                rounds[-1].append({"role": "assistant", "content": text})
            else:
                rounds.append([{"role": "assistant", "content": text}])

        for msg in messages:
            if isinstance(msg, HumanMessage):
                rounds.append([{"role": "user", "content": _content_str(msg.content)}])
            elif isinstance(msg, AIMessage):
                tc = getattr(msg, "tool_calls", None)
                if tc:
                    for call in tc:
                        if call.get("name") == "finish_task":
                            summary = (call.get("args") or {}).get("summary", "")
                            if summary:
                                _append_assistant(_content_str(summary))
                                break
                elif msg.content:
                    _append_assistant(_content_str(msg.content))

        budget = get_config().get("history_token_budget", 100000) // 2
        kept_rounds = []
        used = 0
        for round_msgs in reversed(rounds):
            round_tokens = sum(self.tokenizer.count(it["content"] or "") for it in round_msgs)
            if used + round_tokens > budget:
                break
            kept_rounds.append(round_msgs)
            used += round_tokens
        kept_rounds.reverse()

        items = [it for round_msgs in kept_rounds for it in round_msgs]

        self.db.create_session(session_id)
        if items and items[0]["role"] == "user" and self.db.get_session_name(session_id) == "新对话":
            self.db.rename_session(session_id, items[0]["content"][:10] + "...")

        self.db.save_messages(session_id, items)

        tool_call_count = sum(
            1 for m in messages
            if isinstance(m, AIMessage) and getattr(m, "tool_calls", None)
        )
        token_total = sum(
            self.tokenizer.count(_content_str(getattr(m, "content", "") or "")) for m in messages
        )
        self.db.update_stats(session_id, len(items), tool_call_count, token_total)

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
