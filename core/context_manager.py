import os
import json
import tiktoken
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from config import BASE_DIR

from core.skill_router import skill_router


class ContextManager:
    def __init__(self, max_recent_messages=30, max_tokens=3000):
        self.max_recent_messages = max_recent_messages  # 限制轮数
        self.max_tokens = max_tokens
        self.encoding = tiktoken.get_encoding('cl100k_base')
        self.hot_memory_file = os.path.join(BASE_DIR, "memorys", "hot_memory.json")
        self._init_file()

    def _init_file(self):
        if not os.path.exists(self.hot_memory_file):
            with open(self.hot_memory_file, 'w', encoding='utf-8') as f:
                json.dump([], f)

    def _count_tokens(self, text: str) -> int:
        return len(self.encoding.encode(str(text)))

    def load_hot_memory(self) -> list:
        """【启动时调用】读取历史 JSON 恢复对话"""
        with open(self.hot_memory_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        msgs = []
        for item in data:
            if item['role'] == 'user':
                msgs.append(HumanMessage(content=item['content']))
            else:
                msgs.append(AIMessage(content=item['content']))
        return msgs

    def save_hot_memory(self, messages: list):
        """【每次对话后调用】将所有消息覆盖保存到 JSON，并做滑动窗口裁剪"""
        # 1. 将 LangChain 消息转换为 JSON 字典
        data = []
        for msg in messages:
            # 忽略带工具调用的中间态，只存最终的用户输入和 AI 回复
            if getattr(msg, "tool_calls", None): continue
            if not getattr(msg, "content", ""): continue

            role = "user" if isinstance(msg, HumanMessage) else "assistant"
            data.append({"role": role, "content": msg.content})

        # 2. 滑动窗口裁剪（按轮数限制）
        # 假设一问一答算一轮，我们只保留最近的 N 条消息
        if len(data) > self.max_recent_messages * 2:
            data = data[-(self.max_recent_messages * 2):]

        # 3. 覆盖写回 JSON (原子写入，不搞并发)
        with open(self.hot_memory_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def pack_context(self, messages: list, user_query: str,cold_tools_hint:str="",skills_prompt:str="") -> list:
        """【大管家打包】只管组装 Prompt 和截断，不发任何网络请求"""

        # 极简系统提示词，把“查记忆”的责任甩给大模型
        sys_prompt = """你是一个严谨的智能 AI 助理。
【核心规则】：
1. 如果你不知道用户的偏好或历史事实，请调用 recall_user_memory 工具去检索。
2. 绝对不要自己心算，有需要请调用工具。
3. 任务完成后，请调用 finish_task 结束。
注意：系统已开启自动记忆后台（2min/loop），你不需要主动调用记忆工具。专注执行用户当前的指令即可。
如果你发现任务很复杂，必须立刻调用 create_task_plan 工具，将你要执行的步骤作为参数传进去。
"""

        if skills_prompt:
            sys_prompt+=skills_prompt
            print(f"  -> [大管家] 已注入 {len(skill_router.skills_meta)} 个技能元数据（第一层）")

        if cold_tools_hint:
            sys_prompt += cold_tools_hint
            print(f"  -> [大管家] 已注入冷工具列表")

        packed_messages = [SystemMessage(content=sys_prompt)]
        current_tokens = self._count_tokens(sys_prompt)
        print(f"当前上下文token数：{current_tokens}")

        # 滑动窗口（内存级别截断，防止单次超长输入）
        history = messages[:-1]
        recent_history = history[-self.max_recent_messages:]

        for msg in recent_history:
            if self._count_tokens(getattr(msg, "content", "")) > self.max_tokens:
                continue
            packed_messages.append(msg)

        packed_messages.append(messages[-1])
        return packed_messages


context_mgr = ContextManager()