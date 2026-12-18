# core/engine.py
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
import time
import asyncio
from langgraph.errors import GraphInterrupt
from core.registry import get, trigger_hook, Events
from core.native.config import NATIVE_CONF, DANGEROUS_TOOLS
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

    # ==========================================
    # 公开入口
    # ==========================================

    async def chat(self, session_id: str, user_input: str) -> dict:
        """非流式对话，返回 result dict。"""
        config = self.get_config(session_id)
        inputs = {"messages": [HumanMessage(content=user_input)], "steps": 0}
        result, _ = await self._execute(config, inputs, collect_trace=False)
        self._save_if_done(session_id, result)
        return result

    async def resume(self, session_id: str) -> dict:
        """同意审批并恢复执行。"""
        pending = self.get_pending_approval(session_id)
        if not pending:
            return {"status": "error", "response": "❌ 当前图并未处于等待审批状态，拒绝恢复。", "all_messages": []}

        await trigger_hook(Events.ON_APPROVAL_APPROVED, pending=pending, collect=True)

        config = self.get_config(session_id)
        result, _ = await self._execute(config, None, collect_trace=False)
        self._save_if_done(session_id, result)
        return result

    async def reject(self, session_id: str, reject_messages: list | None = None) -> dict:
        """拒绝审批并恢复执行。"""
        pending = self.get_pending_approval(session_id)
        if not pending:
            return {"status": "error", "response": "❌ 当前图并未处于等待审批状态。", "all_messages": []}

        if reject_messages is None:
            reject_messages = self._build_reject_messages(pending)

        await trigger_hook(Events.ON_APPROVAL_REJECTED, pending=pending, collect=True)

        config = self.get_config(session_id)
        self.graph.update_state(config, {"messages": reject_messages})
        result, _ = await self._execute(config, None, collect_trace=False)
        self._save_if_done(session_id, result)
        return result

    async def stream_trace(self, session_id: str, user_input: str):
        """
        真正的 async generator：先 yield meta（含 status / traces），
        仅当 status == "done" 时才 yield text（审批挂起不 yield 兜底文案，避免固化进历史）。
        """
        config = self.get_config(session_id)
        inputs = {"messages": [HumanMessage(content=user_input)], "steps": 0}
        result, traces = await self._execute(config, inputs, collect_trace=True)
        self._save_if_done(session_id, result)

        yield {"meta": {"status": result["status"], "traces": traces}}
        if result["status"] == "interrupted":
            return
        if result["response"]:
            yield {"text": result["response"]}

    async def resume_stream(self, session_id: str):
        """审批通过的流式版本（供 SSE 用）。"""
        pending = self.get_pending_approval(session_id)
        if not pending:
            yield {"meta": {"status": "error", "traces": []}}
            yield {"text": "❌ 当前图并未处于等待审批状态，拒绝恢复。"}
            return

        await trigger_hook(Events.ON_APPROVAL_APPROVED, pending=pending, collect=True)

        config = self.get_config(session_id)
        result, traces = await self._execute(config, None, collect_trace=True)
        self._save_if_done(session_id, result)

        yield {"meta": {"status": result["status"], "traces": traces}}
        if result["status"] == "interrupted":
            return
        if result["response"]:
            yield {"text": result["response"]}

    async def reject_stream(self, session_id: str, reject_messages: list | None = None):
        """审批拒绝的流式版本（供 SSE 用）。"""
        pending = self.get_pending_approval(session_id)
        if not pending:
            yield {"meta": {"status": "error", "traces": []}}
            yield {"text": "❌ 当前图并未处于等待审批状态。"}
            return

        if reject_messages is None:
            reject_messages = self._build_reject_messages(pending)

        await trigger_hook(Events.ON_APPROVAL_REJECTED, pending=pending, collect=True)

        config = self.get_config(session_id)
        self.graph.update_state(config, {"messages": reject_messages})
        result, traces = await self._execute(config, None, collect_trace=True)
        self._save_if_done(session_id, result)

        yield {"meta": {"status": result["status"], "traces": traces}}
        if result["status"] == "interrupted":
            return
        if result["response"]:
            yield {"text": result["response"]}

    # ==========================================
    # 审批状态查询（唯一入口）
    # ==========================================

    def get_pending_approval(self, session_id: str) -> dict | None:
        """
        当前图是否挂起在审批节点？
        挂起则返回 {"pending_tools": [...], "tool_call_ids": [...], "aimessage": AIMessage}
        否则返回 None。
        """
        config = self.get_config(session_id)
        state = self.graph.get_state(config)
        if not (state.next and "approval" in state.next):
            return None

        last_ai = None
        for msg in reversed(state.values.get("messages", [])):
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                last_ai = msg
                break
        if last_ai is None:
            return None

        dangerous_calls = [
            tc for tc in last_ai.tool_calls if tc["name"] in DANGEROUS_TOOLS
        ]

        try:
            policy = get("system.approval_policy")
            _, reason = policy.needs_approval(state.values)
        except Exception:
            reason = None

        return {
            "pending_tools": [{"name": tc["name"], "args": tc["args"]} for tc in dangerous_calls],
            "tool_call_ids": [tc["id"] for tc in dangerous_calls],
            "aimessage": last_ai,
            "reason": reason,
        }

    def _build_reject_messages(
        self,
        pending: dict,
        reason: str = "❌ 人类拒绝了该高危操作。请直接放弃执行并告知用户。",
    ) -> list[ToolMessage]:
        return [
            ToolMessage(content=reason, tool_call_id=tc_id)
            for tc_id in pending["tool_call_ids"]
        ]

    # ==========================================
    # 统一执行器
    # ==========================================

    async def _execute(self, config, inputs, *, collect_trace: bool = False):
        """
        跑图并统一收集：最终响应、轨迹、审批状态。
        返回 (result_dict, traces)。
        """
        traces = []
        last_ai_content = ""
        last_finish_summary = ""
        interrupted = False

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

        except GraphInterrupt:
            interrupted = True
        except Exception as e:
            log.error(f"❌ [引擎] 运行崩溃: {e}")
            return {
                "status": "error",
                "response": f"\n\n❌ **系统提示：连接大模型失败，请检查您的网络或代理是否开启。**\n(错误详情: {str(e)})",
                "all_messages": [],
            }, traces

        # 统一查状态判审批
        current_state = self.graph.get_state(config)
        if current_state.next and "approval" in current_state.next:
            interrupted = True

        final_response = last_ai_content or last_finish_summary
        if interrupted and not final_response:
            final_response = "⚠️ 该操作触发了安全审批，请等待人类确认。"
        if not interrupted and not final_response:
            final_response = "✅ 操作已成功中止。"

        result = {
            "status": "interrupted" if interrupted else "done",
            "response": final_response,
            "all_messages": current_state.values.get("messages", []),
        }

        # 审批挂起时触发通知钩子
        if interrupted:
            pending = self._pending_from_state(current_state)
            if pending:
                result["pending_tools"] = pending["pending_tools"]
                await trigger_hook(
                    Events.ON_APPROVAL_REQUIRED,
                    state=current_state,
                    pending=pending,
                    collect=True,
                )

        return result, traces

    def _pending_from_state(self, state) -> dict | None:
        """从已取到的 state 里构造 pending 信息（避免再调一次 get_state）。"""
        if not (state.next and "approval" in state.next):
            return None
        last_ai = None
        for msg in reversed(state.values.get("messages", [])):
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                last_ai = msg
                break
        if last_ai is None:
            return None
        dangerous_calls = [
            tc for tc in last_ai.tool_calls if tc["name"] in DANGEROUS_TOOLS
        ]

        try:
            policy = get("system.approval_policy")
            _, reason = policy.needs_approval(state.values)
        except Exception:
            reason = None

        return {
            "pending_tools": [{"name": tc["name"], "args": tc["args"]} for tc in dangerous_calls],
            "tool_call_ids": [tc["id"] for tc in dangerous_calls],
            "aimessage": last_ai,
            "reason": reason,
        }

    def _save_if_done(self, session_id: str, result: dict):
        if result["status"] == "done":
            self.memory_store.save_session_history(session_id, result["all_messages"])
            self.memory_store.save_execution_trace(session_id, result["all_messages"])

    # ==========================================
    # 兼容别名（旧调用方平滑过渡）
    # ==========================================

    async def chat_stream_with_trace(self, session_id: str, user_input: str):
        """
        兼容旧签名：旧调用方是 `gen = await engine.chat_stream_with_trace(...)` + `async for chunk in gen`。
        这里返回一个 async generator 对象（不 await 也能用？不行——旧调用方 await 了，所以这里必须是协程返回生成器）。
        为兼容，保留 await 语义：返回 self.stream_trace(...) 生成的 async gen。
        """
        return self.stream_trace(session_id, user_input)