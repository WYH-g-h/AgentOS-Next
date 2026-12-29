# core/context.py
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage

from core.config import get_config
from core.definitions import keys
from core.definitions.prompt_provider import PromptProviderProtocol
from core.definitions.tokenizer import TokenizerProtocol
from core.logger import log
from core.registry import get


class ContextManager:
    def __init__(self):
        # 阈值不再在 __init__ 固化；每次 pack_for_agent 现读 get_config()（profile 切换立即生效）
        pass

    def _get_tokenizer(self):
        try:
            return get(keys.TOKENIZER, expect=TokenizerProtocol)
        except Exception:
            return None

    def _count_tokens(self, text) -> int:
        if text is None:
            return 0
        if isinstance(text, list):
            total = 0
            for block in text:
                if isinstance(block, dict):
                    btype = block.get("type")
                    if btype == "text":
                        total += self._count_tokens(block.get("text", ""))
                    elif btype in ("image_url", "image"):
                        total += 85
                    else:
                        total += self._count_tokens(str(block))
                else:
                    total += self._count_tokens(str(block))
            return total
        tok = self._get_tokenizer()
        if tok is None:
            return len(str(text))
        return tok.count(text)

    def _msg_tokens(self, msg) -> int:
        tokens = self._count_tokens(getattr(msg, "content", ""))
        if getattr(msg, "tool_calls", None):
            tokens += self._count_tokens(str(msg.tool_calls))
        return tokens

    def _build_system_message(self):
        try:
            prompt_provider = get(keys.PROMPT_PROVIDER, expect=PromptProviderProtocol)
            sys_prompt, _ = prompt_provider.build_system_prompt()
        except Exception:
            sys_prompt = "你是 AI 助手。"
        tokens = self._count_tokens(sys_prompt)
        _cfg = get_config()
        prompt_limit = _cfg.get("prompt_limit", 4000)
        if tokens > prompt_limit:
            log.warning(f"  -> ⚠️ [警告] 系统提示词过长 ({tokens} tokens)")
        return SystemMessage(content=sys_prompt), tokens

    @staticmethod
    def _block_is_valid(block: list) -> bool:
        first = block[0]
        if isinstance(first, AIMessage) and getattr(first, "tool_calls", None):
            expected_ids = {tc["id"] for tc in first.tool_calls}
            got_ids = {m.tool_call_id for m in block[1:] if isinstance(m, ToolMessage)}
            return expected_ids == got_ids
        if isinstance(first, ToolMessage):
            return False
        return True

    def _select_native(self, history: list, max_history_tokens: int) -> tuple[list, int]:
        if not history:
            return [], 0
        blocks = []
        i = 0
        while i < len(history):
            msg = history[i]
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                block = [msg]
                i += 1
                while i < len(history) and isinstance(history[i], ToolMessage):
                    block.append(history[i])
                    i += 1
                blocks.append(block)
            else:
                blocks.append([msg])
                i += 1
        valid_blocks = []
        for block in blocks:
            if self._block_is_valid(block):
                valid_blocks.append(block)
            else:
                log.info("  -> 🧹 [大管家] 丢弃未闭合或孤立的 tool 块")
        blocks = valid_blocks

        selected_blocks = []
        used = 0
        for block in reversed(blocks):
            block_tokens = sum(self._msg_tokens(m) for m in block)
            if used + block_tokens > max_history_tokens:
                break
            selected_blocks.append(block)
            used += block_tokens
        selected_blocks.reverse()
        selected = [m for block in selected_blocks for m in block]
        return selected, used

    def pack_for_agent(self, messages: list) -> list:
        _cfg = get_config()
        max_history_tokens = _cfg.get("history_token_budget", 100000)
        is_cloud = _cfg.get("is_cloud", True)

        sys_msg, sys_tokens = self._build_system_message()
        packed = [sys_msg]
        if not is_cloud:
            log.warning("  -> ⚠️ [大管家] 本地模式使用原生 tool 序列，若本地模型不支持 tool_calls 会失败。")
        selected, history_tokens = self._select_native(messages, max_history_tokens)
        packed.extend(selected)
        final_tokens = sys_tokens + history_tokens
        log.info(
            f"  -> [大管家] 原生模式打包完成。共 {final_tokens} tokens"
            f"（系统 {sys_tokens} + 历史 {history_tokens}）"
        )
        return packed
