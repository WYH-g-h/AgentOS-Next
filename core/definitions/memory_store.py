# core/definitions/memory_store.py
from typing import Protocol, TypedDict, runtime_checkable


class SessionInfo(TypedDict):
    id: str
    name: str
    mtime: float
    message_count: int
    tool_call_count: int
    token_total: int


@runtime_checkable
class MemoryStoreProtocol(Protocol):
    """
    会话历史/轨迹持久化契约。

    语义约定（实现方必须遵守，否则会破坏 engine 的假设）：
      - load_session_history(session_id) 返回「只含 user/assistant 最终回答」的
        LangChain 消息列表（HumanMessage/AIMessage），不含 ToolMessage/工具调用细节。
        这是给下一轮对话注入 inputs 用的「对话骨架」，不是完整轨迹。
      - save_session_history(session_id, messages) 接收完整消息列表（含工具调用），
        内部负责按预算裁剪并只保留 (user, assistant) 轮次的最终回答落库。
      - save_execution_trace(session_id, messages) 落完整轨迹（含 tool_calls/
        ToolMessage），供 UI 展示「执行轨迹」，与 load_session_history 的语义不同。
      - load_traces(session_id) 返回轨迹条目列表（role/content + 可选 tool_calls 等）。
    """
    def list_sessions(self) -> list[SessionInfo]: ...
    def create_session(self, name: str = ...) -> str: ...
    def delete_session(self, session_id: str) -> None: ...
    def rename_session(self, session_id: str, name: str) -> None: ...
    def load_session_history(self, session_id: str) -> list: ...
    def save_session_history(self, session_id: str, messages: list) -> None: ...
    def save_execution_trace(self, session_id: str, messages: list) -> None: ...
    def load_traces(self, session_id: str) -> list: ...
