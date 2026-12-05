import os
import json
import tiktoken
from langchain_core.messages import SystemMessage,HumanMessage,AIMessage,ToolMessage
from config import BASE_DIR,PROMPTS,IS_CLOUD

from core.skill_router import skill_router


class ContextManager:
    def __init__(self):
        self.is_cloud = IS_CLOUD

        # 动态分配窗口大小
        self.max_recent_messages = 100 if self.is_cloud else 10
        self.max_tokens = 30000 if self.is_cloud else 3000
        self.encoding = tiktoken.get_encoding('cl100k_base')

    def _count_tokens(self, text: str) -> int:
        return len(self.encoding.encode(str(text)))

    def _split_into_turns(self, messages: list) -> list:
        """
        把消息按"轮次"切分。一个轮次的边界是 HumanMessage。
        同一条 AIMessage(tool_calls) 及其后续 ToolMessage、
        以及最终的 AIMessage(纯文本) 都属于同一个轮次，绝不拆散。
        """
        turns = []
        current = []
        for msg in messages:
            if isinstance(msg, HumanMessage) and current:
                turns.append(current)
                current = []
            current.append(msg)
        if current:
            turns.append(current)
        return turns

    def _is_valid_turn(self, turn: list) -> bool:
        """
        校验一个轮次内部工具调用链是否完整：
        每个带 tool_calls 的 AIMessage，后面都必须有对应 tool_call_id 的 ToolMessage。
        不完整的轮次（比如审批挂起时）不能直接发给 DeepSeek。
        """
        pending_ids = set()
        for msg in turn:
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                for tc in msg.tool_calls:
                    pending_ids.add(tc["id"])
            elif isinstance(msg, ToolMessage):
                pending_ids.discard(msg.tool_call_id)
        return len(pending_ids) == 0

    def pack_context(self, messages: list, user_query: str) -> list:
        # 1. 系统提示词
        sys_prompt = PROMPTS["system_prompt"]
        skills_prompt = skill_router.get_metadata_prompt()
        if skills_prompt:
            sys_prompt += skills_prompt
            print(f"  -> [大管家] 已注入技能元数据")

        packed_messages = [SystemMessage(content=sys_prompt)]

        # 2. 彻底清洗悬空的 ToolMessage（防止孤儿消息爆 400）
        clean_history = []
        pending_tool_ids = set()

        for msg in messages[:-1]:
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                pending_tool_ids.update(tc["id"] for tc in msg.tool_calls)
                clean_history.append(msg)
            elif isinstance(msg, ToolMessage):
                if msg.tool_call_id in pending_tool_ids:
                    pending_tool_ids.discard(msg.tool_call_id)
                    clean_history.append(msg)
                else:
                    # 这个 ToolMessage 的爹被过滤了，它成了孤儿，直接干掉！
                    pass
            else:
                clean_history.append(msg)

        latest = messages[-1]

        # 3. 按轮次切分清洗后的历史
        turns = self._split_into_turns(clean_history)

        # 4. 从最近往远挑，只保留结构完整的轮次，直到达到上限
        selected_turns = []
        msg_count = 1  # 算上最后的 latest
        for turn in reversed(turns):
            if not self._is_valid_turn(turn):
                print(f"  -> [大管家] 跳过结构不完整的轮次（{len(turn)} 条消息）")
                continue
            if msg_count + len(turn) > self.max_recent_messages:
                break
            selected_turns.append(turn)
            msg_count += len(turn)

        selected_turns.reverse()

        # 5. 拼装
        for turn in selected_turns:
            packed_messages.extend(turn)
        packed_messages.append(latest)

        # 6. 最终安全检查：如果最新一条 `latest` 是 ToolMessage，说明我们的图刚好停在 `tools_node` 后，还没来得及进 `agent_node`，我们强行剥离它，让 agent 重新思考
        # 注意：因为你的 `latest` 通常是 HumanMessage，这一步其实起兜底作用。
        while packed_messages and isinstance(packed_messages[-1], ToolMessage):
            # 如果最后是孤立的 ToolMessage，直接丢掉，迫使 Agent 重新发起工具调用
            packed_messages.pop()

        # 7. Token 统计
        total_text = "".join([str(getattr(m, "content", "")) for m in packed_messages])
        current_tokens = len(self.encoding.encode(total_text))
        print(f"  -> [大管家] 本轮打包完毕，共 {current_tokens} token（模式: {'云端' if self.is_cloud else '本地'}）")

        return packed_messages


context_mgr = ContextManager()