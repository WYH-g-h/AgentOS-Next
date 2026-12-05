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

    def pack_for_agent(self, messages: list) -> list:
        """供去掉 Manager 节点后的 Agent 直接调用"""
        # 1. 系统提示词
        sys_prompt = PROMPTS["system_prompt"]
        skills_prompt = skill_router.get_metadata_prompt()
        if skills_prompt:
            sys_prompt += skills_prompt

        packed_messages = [SystemMessage(content=sys_prompt)]

        # 2. 提取所有历史对话，彻底把工具调用扁平化为纯文本
        clean_history = []
        pending_tools = {}

        # 我们只遍历历史消息（排除最后一条，因为最后一条可能是本轮刚刚生成的 ToolMessage，需要特殊处理）
        for msg in messages[:-1]:
            if isinstance(msg, HumanMessage):
                # 遇到新的用户提问，说明上一轮彻底结束了，清空 pending_tools 防止串线
                pending_tools.clear()
                clean_history.append(msg)
            elif isinstance(msg, AIMessage):
                if getattr(msg, "tool_calls", None):
                    for tc in msg.tool_calls:
                        pending_tools[tc["id"]] = f"[调用工具 {tc['name']}，参数: {tc['args']}]"
                    # 如果模型还输出了思考文本，保留下来
                    if msg.content:
                        clean_history.append(AIMessage(content=msg.content))
                else:
                    if msg.content:
                        clean_history.append(msg)
            elif isinstance(msg, ToolMessage):
                if msg.tool_call_id in pending_tools:
                    desc = pending_tools.pop(msg.tool_call_id)
                    clean_history.append(AIMessage(content=f"{desc}\n执行结果: {msg.content}"))

        # 3. 防爆显存（按模型截断历史，只截取最近的纯文本对话）
        if self.is_cloud:
            final_history = clean_history[-30:]
        else:
            final_history = clean_history[-8:]

        packed_messages.extend(final_history)

        # 4. 拼装最后一条最新消息
        latest = messages[-1]
        if isinstance(latest, ToolMessage):
            # 【极其关键】如果是工具刚跑完，我们要告诉大模型工具结果，但不能破坏结构
            # 所以我们把它伪装成人类的消息发给大模型
            # 找一下这个工具的结果
            tool_desc = f"[系统反馈] 工具执行结果: {latest.content}"
            packed_messages.append(HumanMessage(content=f"{tool_desc}\n请根据上述结果，继续执行任务。"))
        elif isinstance(latest, AIMessage) and getattr(latest, "tool_calls", None):
            # 如果是因为某种原因模型刚生成工具调用就断了，我们直接追加一句催促
            packed_messages.append(HumanMessage(content="请继续执行任务。"))
        else:
            packed_messages.append(latest)

        return packed_messages



context_mgr = ContextManager()