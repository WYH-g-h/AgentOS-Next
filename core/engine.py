from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.errors import GraphInterrupt
from core.registry import get
from config import AGENT_CONF


class AgentEngine:
    def __init__(self):
        # 从微内核拿到编译好的图
        self.graph = get("graph.builder")
        self.memory_store = get("memory.store")

    def get_config(self, session_id: str):
        return {
            "configurable": {"thread_id": session_id},
            "recursion_limit": AGENT_CONF["recursion_limit"],
        }

    async def chat_stream(self, session_id: str, user_input: str):
        """处理一次完整的用户输入，以事件流的形式返回"""
        config = self.get_config(session_id)
        inputs = {"messages": [HumanMessage(content=user_input)], "steps": 0}

        yield await self._run_graph(config, inputs)

    async def resume(self, session_id: str):
        config = self.get_config(session_id)

        current_state = self.graph.get_state(config)
        if not current_state.next or "approval" not in current_state.next:
            yield {"status": "error", "response": "❌ 当前图并未处于等待审批状态，拒绝恢复。", "all_messages": []}
            return
        yield await self._run_graph(config, None)

    async def _run_graph(self, config, inputs):
        result = {"response": "", "all_messages": [], "status": "done"}
        try:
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

        # 自动保存记忆
        if result["status"] == "done" and result["response"]:
            self.memory_store.save_session_history(config["configurable"]["thread_id"], result["all_messages"])
            self.memory_store.save_execution_trace(config["configurable"]["thread_id"], result["all_messages"])

        return result