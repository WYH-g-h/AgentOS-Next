import os
import tiktoken
from langchain_core.messages import SystemMessage,HumanMessage,AIMessage,ToolMessage
from core.native.config import NATIVE_CONF
from core.logger import log
from core.registry import get


TOOL_CALL_PREFIX = "[调用工具 "
TOOL_RESULT_MARK = "\n执行结果: "

class ContextManager:
    # 上下文打包
    def __init__(self):
        self.max_history_tokens = NATIVE_CONF["history_token_budget"]
        self.encoding = tiktoken.get_encoding('cl100k_base')
        self.prompt_limit = NATIVE_CONF["prompt_limit"]

        self._sys_cache_key = None
        self._sys_cache_msg = None
        self._sys_cache_tokens = 0

    def _count_tokens(self, text) -> int:
        if text is None:
            return 0
        if isinstance(text, list):
            text = " ".join(
                str(block.get("text", "")) if isinstance(block, dict) else str(block)
                for block in text
            )
        return len(self.encoding.encode(str(text)))


    def _drop_orphan_tool_results(self, history: list) -> list:
        """丢弃"只有执行结果、没有调用工具"的孤立 AIMessage（窗口截断导致）。"""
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

    def _build_system_message(self) -> tuple[SystemMessage, int]:
        """构造系统提示词 + 返回 token 数；命中缓存则直接复用。"""

        # 向服务要拼装好的提示词和缓存 Key
        prompt_provider = get("system.prompt_provider")
        sys_prompt, cache_key = prompt_provider.build_system_prompt()

        if cache_key == self._sys_cache_key:
            return self._sys_cache_msg, self._sys_cache_tokens

        # 本地防爆
        tokens = self._count_tokens(sys_prompt)
        if tokens > self.prompt_limit:
            log.warning(f"  -> ⚠️ [警告] 系统提示词过长 ({tokens} tokens)，可能导致本地模型爆显存！")

        msg = SystemMessage(content=sys_prompt)
        self._sys_cache_key, self._sys_cache_msg, self._sys_cache_tokens = cache_key, msg, tokens
        return self._sys_cache_msg, self._sys_cache_tokens

    def pack_for_agent(self, messages: list) -> list:
        """供去掉 Manager 节点后的 Agent 直接调用"""
        # 1. 系统提示词
        sys_msg, sys_tokens = self._build_system_message()
        packed_messages = [sys_msg]

        # 2. 提取所有历史对话，彻底把工具调用扁平化为纯文本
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

        # 倒序提取，遇到 Token 超限就斩断
        selected_history = []
        for msg in reversed(flattened_history):
            msg_tokens = self._count_tokens(msg.content)
            if history_tokens_used + msg_tokens > self.max_history_tokens:
                break
            selected_history.append(msg)
            history_tokens_used += msg_tokens

        # 恢复正向顺序
        selected_history.reverse()
        selected_history = self._drop_orphan_tool_results(selected_history)
        packed_messages.extend(selected_history)

        # 6. 处理最后一条最新消息（可能刚执行完工具）
        latest = messages[-1]
        if isinstance(latest, ToolMessage):
            if latest.tool_call_id in pending_tools:
                desc = pending_tools.pop(latest.tool_call_id)
                packed_messages.append(HumanMessage(content=f"{desc}{TOOL_RESULT_MARK}{latest.content}"))
            else:
                packed_messages.append(HumanMessage(content=f"工具执行结果: {latest.content}"))
        else:
            packed_messages.append(latest)

        # 审计日志：系统 + 历史 + 最新一条
        latest_tokens = self._count_tokens(getattr(latest, "content", ""))
        final_tokens = sys_tokens + history_tokens_used + latest_tokens
        log.info(f"  -> [大管家] 上下文打包完成。共 {final_tokens} tokens（系统 {sys_tokens} + 历史 {history_tokens_used} + 最新 {latest_tokens}）")

        return packed_messages

