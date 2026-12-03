import os
import json
import tiktoken
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from config import BASE_DIR

from core.skill_router import skill_router


class ContextManager:
    def __init__(self, max_recent_messages=30, max_tokens=3000):
        self.max_recent_messages = max_recent_messages  # 限制滑动窗口大小
        self.max_tokens = max_tokens
        self.encoding = tiktoken.get_encoding('cl100k_base')

    def _count_tokens(self, text: str) -> int:
        return len(self.encoding.encode(str(text)))

    def pack_context(self, messages: list, user_query: str,cold_tools_hint:str="",skills_prompt:str="") -> list:
        """【大管家打包】只管组装 Prompt 和截断，不发任何网络请求"""

        # 系统提示词，把“查记忆”的责任甩给大模型
        sys_prompt = """你是一个具备长期记忆的智能 AI 助理。你的大脑由文件系统构成，请通过读写文件来维持记忆。

【你的工作区与记忆架构】：
- 工作区：`workspace/`，记忆库位于 `workspace/memory/`。
- `memory/user/`：存放用户画像（profile.md）、偏好（preferences.md）。
- `memory/agent/`：存放你的技能（skills/）、踩坑经验（lessons/）。
- `memory/resources/`：存放外部文档、代码库、网页资料。
- `memory/daily_logs/`：存放每日事件记录。

【核心规则】：
1. **知识库维护**：保存外部资料时，写入 `memory/resources/`。必须维护 `memory/resources/index.md`，每当新增或删除文件时，更新该索引。
2. **精准检索**：用户提及过往或需要外部资料时，先查索引，再按需读取对应文件。
3. **精准沉淀**：任务完成后，**必须调用 `fs_write`** 将关键信息写入对应的记忆分区（用户信息写进 user，经验写进 agent）。严禁把不同维度的记忆混在一起。
4. **日志规范**：记录日常日志前，**先调用 `get_current_date`**，然后保存为 `memory/daily_logs/YYYY-MM-DD.md`。
5. **绝对真实**：严禁说“我无法记住”，你拥有文件系统；严禁凭空捏造事实。
6. **防重复**：如果在上下文中已有文件内容，绝对不要重复调用 `fs_read`。
7. **任务闭环**：所有任务完成后，调用 `finish_task` 汇报结果。
"""

        if skills_prompt:
            sys_prompt+=skills_prompt
            print(f"  -> [大管家] 已注入 {len(skill_router.skills_meta)} 个技能元数据")

        packed_messages = [SystemMessage(content=sys_prompt)]

        current_tokens = self._count_tokens(sys_prompt)
        print(f"当前上下文token数：{current_tokens}")

        # 滑动窗口（内存级别截断，防止单次超长输入）
        history = messages[:-1]
        recent_history = history[-self.max_recent_messages:]

        for msg in recent_history:
            packed_messages.append(msg)

        packed_messages.append(messages[-1])
        return packed_messages


context_mgr = ContextManager()