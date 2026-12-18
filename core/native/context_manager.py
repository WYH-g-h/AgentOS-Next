# core/native/context_manager.py
import os
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from core.native.config import NATIVE_CONF, IS_CLOUD
from core.logger import log
from core.registry import get


TOOL_CALL_PREFIX = "[调用工具 "
TOOL_RESULT_MARK = "\n执行结果: "


class ContextManager:
    def __init__(self):
        self.max_history_tokens = NATIVE_CONF["history_token_budget"]
        self.prompt_limit = NATIVE_CONF["prompt_limit"]
        self.tokenizer = get("system.tokenizer")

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

    # ==========================================
    # 本地模式用：丢弃孤立工具结果
    # ==========================================

    def _drop_orphan_tool_results(self, history: list) -> list:
        cleaned = []
        for msg in history:
            if not isinstance(msg, AIMessage):
                cleaned.append(msg)
                continue

            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            has_call = TOOL_CALL_PREFIX in content
            has_result = TOOL_RESULT_MARK in content

            if has_result and not has_call:
                log.info(f"  -> 🧹 [大管家] 丢弃孤立工具结果: {content[:60]}...")
                continue
            cleaned.append(msg)

        return cleaned

    # ==========================================
    # 系统提示词（带缓存）
    # ==========================================

    def _build_system_message(self) -> tuple[SystemMessage, int]:
        prompt_provider = get("system.prompt_provider")
        sys_prompt, cache_key = prompt_provider.build_system_prompt()

        if cache_key == self._sys_cache_key:
            return self._sys_cache_msg, self._sys_cache_tokens

        tokens = self._count_tokens(sys_prompt)
        if tokens > self.prompt_limit:
            log.warning(f"  -> ⚠️ [警告] 系统提示词过长 ({tokens} tokens)，可能导致本地模型爆显存！")

        msg = SystemMessage(content=sys_prompt)
        self._sys_cache_key, self._sys_cache_msg, self._sys_cache_tokens = cache_key, msg, tokens
        return self._sys_cache_msg, self._sys_cache_tokens

    # ==========================================
    # 云端：原生 tool 序列（不折叠）
    # ==========================================

    @staticmethod
    def _block_is_valid(block: list) -> bool:
        """原子块闭合校验：
        - AIMessage(tool_calls) 块：tool_calls id 集合必须等于块内 ToolMessage 的 tool_call_id 集合
        - 孤立 ToolMessage 块（前面没有 AIMessage(tool_calls)）：丢弃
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

        # 切成原子块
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

        # 闭合校验：过滤掉未闭合 / 孤立的块
        valid_blocks = []
        for block in blocks:
            if self._block_is_valid(block):
                valid_blocks.append(block)
            else:
                log.info("  -> 🧹 [大管家] 丢弃未闭合或孤立的 tool 块")
        blocks = valid_blocks

        # 从后往前累加 token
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

    def _pack_native(self, messages: list, sys_msg: SystemMessage, sys_tokens: int) -> list:
        packed = [sys_msg]
        # 完整 messages 纳入切块（含最后一条），保证 ToolMessage 和它的 AIMessage(tool_calls) 在同一块
        selected, history_tokens = self._select_native(messages)
        packed.extend(selected)

        final_tokens = sys_tokens + history_tokens
        log.info(
            f"  -> [大管家] 原生模式打包完成。共 {final_tokens} tokens"
            f"（系统 {sys_tokens} + 历史 {history_tokens}）"
        )
        return packed

    # ==========================================
    # 本地：扁平化（兼容小模型）
    # ==========================================

    def _pack_flattened(self, messages: list, sys_msg: SystemMessage, sys_tokens: int) -> list:
        packed_messages = [sys_msg]

        pending_tools = {}
        history_tokens_used = 0
        flattened_history = []

        for msg in messages[:-1]:
            if isinstance(msg, HumanMessage):
                pending_tools.clear()
                flattened_history.append(msg)
            elif isinstance(msg, AIMessage):
                if getattr(msg, "tool_calls", None):
                    for tc in msg.tool_calls:
                        pending_tools[tc["id"]] = f"{TOOL_CALL_PREFIX}{tc['name']}，参数: {tc['args']}]"
                    if msg.content:
                        flattened_history.append(AIMessage(content=msg.content))
                else:
                    if msg.content:
                        flattened_history.append(msg)
            elif isinstance(msg, ToolMessage):
                if msg.tool_call_id in pending_tools:
                    desc = pending_tools.pop(msg.tool_call_id)
                    flattened_history.append(AIMessage(content=f"{desc}{TOOL_RESULT_MARK}{msg.content}"))

        selected_history = []
        for msg in reversed(flattened_history):
            msg_tokens = self._count_tokens(msg.content)
            if history_tokens_used + msg_tokens > self.max_history_tokens:
                break
            selected_history.append(msg)
            history_tokens_used += msg_tokens

        selected_history.reverse()
        selected_history = self._drop_orphan_tool_results(selected_history)
        packed_messages.extend(selected_history)

        if messages:
            latest = messages[-1]
            if isinstance(latest, ToolMessage):
                if latest.tool_call_id in pending_tools:
                    desc = pending_tools.pop(latest.tool_call_id)
                    packed_messages.append(HumanMessage(content=f"{desc}{TOOL_RESULT_MARK}{latest.content}"))
                else:
                    packed_messages.append(HumanMessage(content=f"工具执行结果: {latest.content}"))
            else:
                packed_messages.append(latest)

        latest_tokens = self._count_tokens(getattr(messages[-1], "content", "")) if messages else 0
        final_tokens = sys_tokens + history_tokens_used + latest_tokens
        log.info(
            f"  -> [大管家] 上下文打包完成。共 {final_tokens} tokens"
            f"（系统 {sys_tokens} + 历史 {history_tokens_used} + 最新 {latest_tokens}）"
        )
        return packed_messages

    # ==========================================
    # 对外入口
    # ==========================================

    def pack_for_agent(self, messages: list) -> list:
        sys_msg, sys_tokens = self._build_system_message()

        if IS_CLOUD:
            return self._pack_native(messages, sys_msg, sys_tokens)
        return self._pack_flattened(messages, sys_msg, sys_tokens)