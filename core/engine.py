from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
import time
import asyncio
from langgraph.errors import GraphInterrupt
from core.registry import get
from core.native.config import NATIVE_CONF,DANGEROUS_TOOLS
from core.logger import log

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

    async def chat_stream_with_trace(self, session_id: str, user_input: str):
        """
        专供前端调用的终极方法：
        返回 (完整文本, 执行轨迹列表)，同时支持模拟打字机流式输出。
        """
        config = self.get_config(session_id)
        inputs = {"messages": [HumanMessage(content=user_input)], "steps": 0}

        traces = []
        try:
            # 1. 跑图并收集轨迹 (用 stream_mode="updates")
            async for event in self.graph.astream(inputs, stream_mode="updates", config=config):
                for node_name, state_update in event.items():
                    if not state_update or "messages" not in state_update:
                        continue

                    msg = state_update["messages"][-1]
                    timestamp = time.strftime("%H:%M:%S", time.localtime())

                    if node_name == "agent" and isinstance(msg, AIMessage):
                        if getattr(msg, "tool_calls", []):
                            for tc in msg.tool_calls:
                                traces.append({
                                    "type": "tool_call", "time": timestamp,
                                    "name": tc["name"], "args": tc["args"],
                                    "desc": f"🤖 决定调用工具: {tc['name']}"
                                })
                        elif msg.content:
                            traces.append({"type": "text", "time": timestamp, "desc": "💬 模型直接回答"})

                    elif node_name == "tools":
                        content = str(msg.content)
                        preview = content[:100] + "..." if len(content) > 100 else content
                        traces.append({
                            "type": "tool_result", "time": timestamp,
                            "desc": "⚙️ 工具执行完毕", "preview": preview
                        })

        except Exception as e:
            # 捕获网络错误或其他致命错误
            log.error(f"❌ [引擎] 运行崩溃: {e}")

            async def error_generator():
                yield {"meta": {"status": "error", "traces": traces}}
                yield {"text": f"\n\n❌ **系统提示：连接大模型失败，请检查您的网络或代理是否开启。**\n(错误详情: {str(e)})"}
                await asyncio.sleep(0.01)

            return error_generator()

        # 2. 获取最终状态
        state = self.graph.get_state(config)
        is_interrupted = state.next and "approval" in state.next

        final_response = "（任务执行完毕）"
        if state.values.get("messages"):
            last_msg = state.values["messages"][-1]
            if isinstance(last_msg, AIMessage) and last_msg.content:
                final_response = last_msg.content

        # 保存记忆
        self.memory_store.save_session_history(session_id, state.values["messages"])
        self.memory_store.save_execution_trace(session_id, state.values["messages"])

        # 3. 引擎层的“模拟打字机”（这里采用异步生成器，不仅兼容性极好，还不卡主线程）
        # 注意：这里用 yield 抛出数据，前端用 async for 接收。
        async def response_generator():
            # 先抛出元数据（告诉前端这次的状态和轨迹）
            yield {"meta": {"status": "interrupted" if is_interrupted else "done", "traces": traces}}

            # 然后一个字一个字抛出文本
            for char in final_response:
                yield {"text": char}
                await asyncio.sleep(0.015)  # 打字速度控制

        return response_generator()