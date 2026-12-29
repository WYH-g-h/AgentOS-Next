# extensions/native/memory/memory_policy.py
"""
记忆策略（与存储分离）：
- 把完整消息序列裁剪成「(user, assistant) 成对、只保留最终回答」的对话骨架
- 按 history_token_budget 预算裁剪
- 统计 message_count / tool_call_count / token_total

存储（MemoryStore）只负责存取；策略（MemoryPolicy）负责裁剪/保留/统计。
换存储实现（Redis/S3）时策略复用；换策略时存储不动。
"""
from langchain_core.messages import AIMessage, HumanMessage

from core.config import get_config


def _content_str(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(
            b.get("text", "") for b in c
            if isinstance(b, dict) and b.get("type") == "text"
        )
    return str(c or "")


class MemoryPolicy:
    """记忆策略：成对裁剪 + 只留最终回答 + 预算。"""

    def __init__(self, tokenizer):
        self.tokenizer = tokenizer

    def build_paired_rounds(self, messages: list) -> list:
        """
        把完整消息序列转成 [(user, assistant), ...] 轮次（只保留最终回答）。
        工具调用（AIMessage.tool_calls + ToolMessage）被折叠：只取 finish_task 的 summary
        或 AIMessage 的最终 content。
        """
        rounds = []

        def _append_assistant(text: str):
            if not text:
                return
            if rounds and rounds[-1] and rounds[-1][0]["role"] == "user":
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
        return rounds

    def trim_rounds_by_budget(self, rounds: list) -> list:
        """按 history_token_budget//2 预算，从尾部保留轮次。"""
        budget = get_config().get("history_token_budget", 100000) // 2
        kept = []
        used = 0
        for round_msgs in reversed(rounds):
            round_tokens = sum(self.tokenizer.count(it["content"] or "") for it in round_msgs)
            if used + round_tokens > budget:
                break
            kept.append(round_msgs)
            used += round_tokens
        kept.reverse()
        return kept

    def flatten_rounds(self, kept_rounds: list) -> list:
        return [it for round_msgs in kept_rounds for it in round_msgs]

    def compute_stats(self, messages: list) -> dict:
        """统计：message_count（最终落库条数由调用方给）、tool_call_count、token_total。"""
        tool_call_count = sum(
            1 for m in messages
            if isinstance(m, AIMessage) and getattr(m, "tool_calls", None)
        )
        token_total = sum(
            self.tokenizer.count(_content_str(getattr(m, "content", "") or "")) for m in messages
        )
        return {"tool_call_count": tool_call_count, "token_total": token_total}
