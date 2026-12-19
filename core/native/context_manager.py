# core/native/context_manager.py
from langchain_core.messages import SystemMessage, AIMessage, ToolMessage
from core.native.config import NATIVE_CONF, IS_CLOUD
from core.logger import log
from core.registry import get
from core.definitions.tokenizer import TokenizerProtocol
from core.definitions.prompt_provider import PromptProviderProtocol


class ContextManager:
    def __init__(self):
        self.max_history_tokens = NATIVE_CONF["history_token_budget"]
        self.prompt_limit = NATIVE_CONF["prompt_limit"]
        self.tokenizer: TokenizerProtocol = get("system.tokenizer", expect=TokenizerProtocol)

        self._sys_cache_key = None
        self._sys_cache_msg = None
        self._sys_cache_tokens = 0

    def _count_tokens(self, text) -> int:
        return self.tokenizer.count(text)

    def _msg_tokens(self, msg) -> int:
        tokens = self._count_tokens(getattr(msg, "content", ""))
        if getattr(msg, "tool_calls", None):
            tokens += self._count_tokens(str(msg.tool_calls))
        return tokens

    def _build_system_message(self) -> tuple[SystemMessage, int]:
        prompt_provider: PromptProviderProtocol = get("system.prompt_provider", expect=PromptProviderProtocol)
        sys_prompt, cache_key = prompt_provider.build_system_prompt()

        if cache_key == self._sys_cache_key:
            return self._sys_cache_msg, self._sys_cache_tokens

        tokens = self._count_tokens(sys_prompt)
        if tokens > self.prompt_limit:
            log.warning(f"  -> ⚠️ [警告] 系统提示词过长 ({tokens} tokens)，可能导致本地模型爆显存！")

        msg = SystemMessage(content=sys_prompt)
        self._sys_cache_key, self._sys_cache_msg, self._sys_cache_tokens = cache_key, msg, tokens
        return self._sys_cache_msg, self._sys_cache_tokens

    @staticmethod
    def _block_is_valid(block: list) -> bool:
        """原子块闭合校验：
        - AIMessage(tool_calls) 块：tool_calls id 集合必须等于块内 ToolMessage 的 tool_call_id 集合
        - 孤立 ToolMessage 块：丢弃
        """
        first = block[0]
        if isinstance(first, AIMessage) and getattr(first, "tool_calls", None):
            expected_ids = {tc["id"] for tc in first.tool_calls}
            got_ids = {m.tool_call_id for m in block[1:] if isinstance(m, ToolMessage)}
            return expected_ids == got_ids
        if isinstance(first, ToolMessage):
            return False
        return True

    def _select_native(self, history: list) -> tuple[list, int]:
        """
        从后往前按 token 预算保留历史，把 AIMessage(tool_calls) 和紧随的 ToolMessage
        绑定为原子块，整块保留或整块丢弃；丢弃未闭合/孤立块（防止 API 400）。
        """
        if not history:
            return [], 0

        blocks: list[list] = []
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
            if used + block_tokens > self.max_history_tokens:
                break
            selected_blocks.append(block)
            used += block_tokens

        selected_blocks.reverse()
        selected = [m for block in selected_blocks for m in block]
        return selected, used

    def pack_for_agent(self, messages: list) -> list:
        sys_msg, sys_tokens = self._build_system_message()
        packed = [sys_msg]

        if not IS_CLOUD:
            log.warning("  -> ⚠️ [大管家] 本地模式使用原生 tool 序列，若本地模型不支持 tool_calls 会失败，请改用云端或换支持 tool 的模型。")

        selected, history_tokens = self._select_native(messages)
        packed.extend(selected)

        final_tokens = sys_tokens + history_tokens
        log.info(
            f"  -> [大管家] 原生模式打包完成。共 {final_tokens} tokens"
            f"（系统 {sys_tokens} + 历史 {history_tokens}）"
        )
        return packed