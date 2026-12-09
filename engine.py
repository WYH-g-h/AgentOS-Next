from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.errors import GraphInterrupt
from core.registry import get
from core.native.config import NATIVE_CONF,DANGEROUS_TOOLS

class AgentEngine:
    def __init__(self):
        # 从微内核拿到编译好的图
        self.graph = get("graph.builder")
        self.memory_store = get("memory.store")

    def get_config(self, session_id: str):
        return {
            "configurable": {"thread_id": session_id},
            "recursion_limit": NATIVE_CONF["recursion_limit"],
        }

    async def chat_stream(self, session_id: str, user_input: str):
        """处理一次完整的用户输入，以事件流的形式返回"""
        config = self.get_config(session_id)
        inputs = {"messages": [HumanMessage(content=user_input)], "steps": 0}

        yield await self._run_graph(config, inputs)

    async def resume(self, session_id: str):
        """同意审批并恢复执行"""
        config = self.get_config(session_id)

        current_state = self.graph.get_state(config)
        if not current_state.next or "approval" not in current_state.next:
            yield {"status": "error", "response": "❌ 当前图并未处于等待审批状态，拒绝恢复。", "all_messages": []}
            return
        yield await self._run_graph(config, None)

    async def reject(self, session_id: str, reject_messages: list):
        """拒绝审批并恢复执行"""
        config = self.get_config(session_id)
        # 直接注入拒绝的 ToolMessage
        self.graph.update_state(config, {"messages": reject_messages})
        # 恢复图运行
        yield await self._run_graph(config, None)

    async def _run_graph(self, config, inputs):
        result = {"response": "", "all_messages": [], "status": "done"}
        try:
            # 这里的 for 循环如果图挂起了，它会自动结束循环，不会抛异常
            async for event in self.graph.astream(inputs, stream_mode="values", config=config):
                if "messages" not in event or not event["messages"]:
                    continue
                result["all_messages"] = event["messages"]
                last = event["messages"][-1]
                if isinstance(last, AIMessage):
                    if last.content:
                        result["response"] = last.content
                    elif getattr(last, "tool_calls", []):
                        for tc in last.tool_calls:
                            if tc["name"] == "finish_task":
                                result["response"] = tc["args"].get("summary", "")
        except GraphInterrupt:
            result["status"] = "interrupted"
        except Exception as e:
            result["status"] = "error"
            result["response"] = f"❌ 引擎崩溃: {str(e)}"

        #  核心修复：不管异常有没有抛，直接查图的状态！
        current_state = self.graph.get_state(config)
        if current_state.next and "approval" in current_state.next:
            result["status"] = "interrupted"

            # 核心：把需要审批的工具名和参数打包给前端
            if current_state.values.get("messages"):
                last_msg = current_state.values["messages"][-1]
                if hasattr(last_msg, "tool_calls"):
                    result["pending_tools"] = [
                        {"name": tc["name"], "args": tc["args"]}
                        for tc in last_msg.tool_calls
                        if tc["name"] in DANGEROUS_TOOLS
                    ]

            # 如果模型没有生成文本，给个默认提示
            if not result["response"]:
                result["response"] = "⚠️ 该操作触发了安全审批，请等待人类确认。"

        # 自动保存记忆（只在真正跑完时保存）
        if result["status"] == "done":
            #  核心兜底：如果跑完了但没文本（比如拒绝了工具后模型沉默）
            if not result["response"]:
                result["response"] = "✅ 操作已成功中止。"

            self.memory_store.save_session_history(config["configurable"]["thread_id"], result["all_messages"])
            self.memory_store.save_execution_trace(config["configurable"]["thread_id"], result["all_messages"])

        return result