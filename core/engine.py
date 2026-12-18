# core/engine.py
from langchain_core.messages import HumanMessage, AIMessage
import time
from core.registry import get
from core.native.config import NATIVE_CONF
from core.logger import log


class AgentEngine:
    def __init__(self):
        self.graph = get("graph.builder")
        self.memory_store = get("memory.store")

    def get_config(self, session_id: str):
        return {
            "configurable": {"thread_id": session_id},
            "recursion_limit": NATIVE_CONF["recursion_limit"],
        }

    async def chat(self, session_id: str, user_input: str) -> dict:
        """非流式对话，返回 result dict。"""
        config = self.get_config(session_id)
        inputs = {"messages": [HumanMessage(content=user_input)], "steps": 0}
        result, _ = await self._execute(config, inputs, collect_trace=False)
        self._save(session_id, result)
        return result

    async def stream_trace(self, session_id: str, user_input: str):
        """
        真正的实时流：图跑图过程中边跑边 yield 事件：
          {"event": "tool_call", "data": {"name", "args", "time", "desc"}}
          {"event": "tool_result", "data": {"preview", "time", "desc"}}
          {"event": "text_done", "data": {"time", "desc"}}
          {"event": "meta", "data": {"status", "traces"}}
          {"event": "text", "data": {"text"}}
        最后图跑完 yield meta + text。
        """
        config = self.get_config(session_id)
        inputs = {"messages": [HumanMessage(content=user_input)], "steps": 0}

        traces = []
        last_ai_content = ""
        last_finish_summary = ""

        try:
            async for event in self.graph.astream(inputs, stream_mode="updates", config=config):
                for node_name, state_update in event.items():
                    if not state_update or "messages" not in state_update:
                        continue

                    msg = state_update["messages"][-1]
                    timestamp = time.strftime("%H:%M:%S", time.localtime())

                    if node_name == "agent" and isinstance(msg, AIMessage):
                        if getattr(msg, "tool_calls", []):
                            for tc in msg.tool_calls:
                                item = {
                                    "type": "tool_call", "time": timestamp,
                                    "name": tc["name"], "args": tc["args"],
                                    "desc": f"🤖 决定调用工具: {tc['name']}"
                                }
                                traces.append(item)
                                yield {"event": "tool_call", "data": {
                                    "name": tc["name"], "args": tc["args"],
                                    "time": timestamp, "desc": item["desc"]
                                }}
                                if tc["name"] == "finish_task":
                                    last_finish_summary = tc["args"].get("summary", "")
                        elif msg.content:
                            last_ai_content = msg.content
                            item = {"type": "text", "time": timestamp, "desc": "💬 模型直接回答"}
                            traces.append(item)
                            yield {"event": "text_done", "data": {"time": timestamp, "desc": item["desc"]}}

                    elif node_name == "tools":
                        content = str(msg.content)
                        preview = content[:100] + "..." if len(content) > 100 else content
                        item = {
                            "type": "tool_result", "time": timestamp,
                            "desc": "⚙️ 工具执行完毕", "preview": preview
                        }
                        traces.append(item)
                        yield {"event": "tool_result", "data": {"preview": preview, "time": timestamp, "desc": item["desc"]}}

        except Exception as e:
            log.error(f"❌ [引擎] 运行崩溃: {e}")
            error_text = f"\n\n❌ **系统提示：连接大模型失败，请检查您的网络或代理是否开启。**\n(错误详情: {str(e)})"
            yield {"event": "meta", "data": {"status": "error", "traces": traces}}
            yield {"event": "text", "data": {"text": error_text}}
            return

        # 图跑完，取最终状态
        current_state = self.graph.get_state(config)
        final_response = last_ai_content or last_finish_summary
        if not final_response:
            final_response = "（模型未返回文本内容）"

        result = {
            "status": "done",
            "response": final_response,
            "all_messages": current_state.values.get("messages", []),
        }
        self._save(session_id, result)

        yield {"event": "meta", "data": {"status": "done", "traces": traces}}
        yield {"event": "text", "data": {"text": final_response}}

    async def _execute(self, config, inputs, *, collect_trace: bool = False):
        """非流式执行器：跑图并收集最终响应、轨迹。返回 (result_dict, traces)。"""
        traces = []
        last_ai_content = ""
        last_finish_summary = ""

        try:
            async for event in self.graph.astream(inputs, stream_mode="updates", config=config):
                for node_name, state_update in event.items():
                    if not state_update or "messages" not in state_update:
                        continue

                    msg = state_update["messages"][-1]
                    timestamp = time.strftime("%H:%M:%S", time.localtime())

                    if node_name == "agent" and isinstance(msg, AIMessage):
                        if getattr(msg, "tool_calls", []):
                            for tc in msg.tool_calls:
                                if collect_trace:
                                    traces.append({
                                        "type": "tool_call", "time": timestamp,
                                        "name": tc["name"], "args": tc["args"],
                                        "desc": f"🤖 决定调用工具: {tc['name']}"
                                    })
                                if tc["name"] == "finish_task":
                                    last_finish_summary = tc["args"].get("summary", "")
                        elif msg.content:
                            last_ai_content = msg.content
                            if collect_trace:
                                traces.append({"type": "text", "time": timestamp, "desc": "💬 模型直接回答"})

                    elif node_name == "tools":
                        content = str(msg.content)
                        if collect_trace:
                            preview = content[:100] + "..." if len(content) > 100 else content
                            traces.append({
                                "type": "tool_result", "time": timestamp,
                                "desc": "⚙️ 工具执行完毕", "preview": preview
                            })

        except Exception as e:
            log.error(f"❌ [引擎] 运行崩溃: {e}")
            return {
                "status": "error",
                "response": f"\n\n❌ **系统提示：连接大模型失败，请检查您的网络或代理是否开启。**\n(错误详情: {str(e)})",
                "all_messages": [],
            }, traces

        current_state = self.graph.get_state(config)
        final_response = last_ai_content or last_finish_summary
        if not final_response:
            final_response = "（模型未返回文本内容）"

        result = {
            "status": "done",
            "response": final_response,
            "all_messages": current_state.values.get("messages", []),
        }
        return result, traces

    def _save(self, session_id: str, result: dict):
        if result["status"] == "done":
            self.memory_store.save_session_history(session_id, result["all_messages"])
            self.memory_store.save_execution_trace(session_id, result["all_messages"])