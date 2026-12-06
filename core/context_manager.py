import os
import tiktoken
from langchain_core.messages import SystemMessage,HumanMessage,AIMessage,ToolMessage
from config import MEMORY_DIR,AGENT_CONF
import hashlib

from core.skill_router import skill_router

TOOL_CALL_PREFIX = "[调用工具 "
TOOL_RESULT_MARK = "\n执行结果: "
class ContextManager:
    def __init__(self):
        # 动态分配窗口大小
        self.max_history_tokens = AGENT_CONF["history_token_budget"]
        self.encoding = tiktoken.get_encoding('cl100k_base')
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
                print(f"  -> 🧹 [大管家] 丢弃孤立工具结果: {content[:60]}...")
                continue
            cleaned.append(msg)

        return cleaned

    def _build_system_message(self) -> tuple[SystemMessage, int]:
        """构造系统提示词 + 返回 token 数；命中缓存则直接复用。"""
        sys_prompt = AGENT_CONF["system_prompt"]
        index_mtime = 0.0
        index_path = os.path.join(MEMORY_DIR, "index.md")
        # 加记忆根索引
        if AGENT_CONF["inject_memory_index"]:
            try:
                if os.path.exists(index_path):
                    index_mtime = os.path.getmtime(index_path)
                    with open(index_path, 'r', encoding='utf-8') as f:
                        index_content = f.read()
                    # 索引截断
                    if len(index_content) > AGENT_CONF["index_max_chars"]:
                        index_content = index_content[:AGENT_CONF["index_max_chars"]] + \
                                        "\n\n...[总目录过长，已截断。如需更多细节，请读取具体分类下的子 index.md]..."
                    sys_prompt += f"\n\n【当前记忆库全局总目录】\n{index_content}\n（注意：以上只是目录，若要查看详细内容，请调用 `fs_read` 读取具体文件）"
            except Exception as e:
                print(f"  -> ⚠️ [大管家] 注入记忆索引失败: {e}")
        # 加技能元数据
        skills_prompt = skill_router.get_metadata_prompt()
        if skills_prompt:
            sys_prompt += skills_prompt

        # 缓存 key：提示词本体 + index.md mtime + 技能元数据哈希
        skills_hash = hashlib.md5((skills_prompt or "").encode("utf-8")).hexdigest()
        key = (AGENT_CONF["system_prompt"], index_mtime, skills_hash)

        if key == self._sys_cache_key:
            return self._sys_cache_msg, self._sys_cache_tokens
        # 本地防爆
        tokens = self._count_tokens(sys_prompt)
        if tokens > AGENT_CONF["prompt_limit"]:
            print(f"  -> ⚠️ [警告] 系统提示词过长 ({tokens} tokens)，可能导致本地模型爆显存！")

        msg = SystemMessage(content=sys_prompt)
        self._sys_cache_key, self._sys_cache_msg, self._sys_cache_tokens = key, msg, tokens
        return msg, tokens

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
                packed_messages.append(AIMessage(content=f"{desc}{TOOL_RESULT_MARK}{latest.content}"))
            else:
                packed_messages.append(AIMessage(content=f"工具执行结果: {latest.content}"))
        else:
            packed_messages.append(latest)

        # 审计日志：系统 + 历史 + 最新一条
        latest_tokens = self._count_tokens(getattr(latest, "content", ""))
        final_tokens = sys_tokens + history_tokens_used + latest_tokens
        print(
            f"  -> [大管家] 上下文打包完成。共 {final_tokens} tokens（系统 {sys_tokens} + 历史 {history_tokens_used} + 最新 {latest_tokens}）")

        return packed_messages



context_mgr = ContextManager()