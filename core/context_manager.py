import os
import tiktoken
from langchain_core.messages import SystemMessage,HumanMessage,AIMessage,ToolMessage
from config import MEMORY_DIR,AGENT_CONF

from core.skill_router import skill_router


class ContextManager:
    def __init__(self):
        # 动态分配窗口大小
        self.max_history_tokens = AGENT_CONF["history_token_budget"]
        self.encoding = tiktoken.get_encoding('cl100k_base')

    def _count_tokens(self, text: str) -> int:
        return len(self.encoding.encode(str(text)))


    def pack_for_agent(self, messages: list) -> list:
        """供去掉 Manager 节点后的 Agent 直接调用"""
        # 1. 系统提示词
        sys_prompt = AGENT_CONF["system_prompt"]

        if AGENT_CONF["inject_memory_index"]:
            try:
                index_path = os.path.join(MEMORY_DIR, "index.md")
                if os.path.exists(index_path):
                    with open(index_path, 'r', encoding='utf-8') as f:
                        index_content = f.read()
                    if len(index_content) > AGENT_CONF["index_max_chars"]:
                        index_content = index_content[:AGENT_CONF["index_max_chars"]] + "\n\n...[总目录过长，已截断。如需更多细节，请读取具体分类下的子 index.md]..."
                    sys_prompt += f"\n\n【当前记忆库全局总目录】\n{index_content}\n（注意：以上只是目录，若要查看详细内容，请调用 `fs_read` 读取具体文件）"
            except Exception as e:
                print(f"  -> ⚠️ [大管家] 注入记忆索引失败: {e}")

        skills_prompt = skill_router.get_metadata_prompt()
        if skills_prompt:
            sys_prompt += skills_prompt

        sys_tokens = self._count_tokens(sys_prompt)
        if sys_tokens > 2000 and not self.is_cloud:
            print(f"  -> ⚠️ [警告] 系统提示词过长 ({sys_tokens} tokens)，可能导致本地模型爆显存！")

        packed_messages = [SystemMessage(content=sys_prompt)]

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
                        pending_tools[tc["id"]] = f"[调用工具 {tc['name']}，参数: {tc['args']}]"
                    if msg.content:
                        flattened_history.append(AIMessage(content=msg.content))
                else:
                    if msg.content:
                        flattened_history.append(msg)
            elif isinstance(msg, ToolMessage):
                if msg.tool_call_id in pending_tools:
                    desc = pending_tools.pop(msg.tool_call_id)
                    flattened_history.append(AIMessage(content=f"{desc}\n执行结果: {msg.content}"))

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

        packed_messages = [SystemMessage(content=sys_prompt)]
        packed_messages.extend(selected_history)

        # 6. 处理最后一条最新消息（可能刚执行完工具）
        latest = messages[-1]
        if isinstance(latest, ToolMessage):
            if latest.tool_call_id in pending_tools:
                desc = pending_tools.pop(latest.tool_call_id)
                packed_messages.append(AIMessage(content=f"{desc}\n执行结果: {latest.content}"))
            else:
                packed_messages.append(AIMessage(content=f"工具执行结果: {latest.content}"))
            packed_messages.append(HumanMessage(content="请根据上述工具执行结果，继续执行任务。"))
        elif isinstance(latest, AIMessage) and getattr(latest, "tool_calls", None):
            packed_messages.append(HumanMessage(content="请继续执行任务。"))
        else:
            packed_messages.append(latest)

        # 7. 打印最终审计报告
        final_tokens = sum(self._count_tokens(m.content) for m in packed_messages)
        print(f"  -> [大管家] 上下文打包完成。共 {final_tokens} tokens（系统 {sys_tokens} + 历史 {history_tokens_used}）")

        return packed_messages



context_mgr = ContextManager()