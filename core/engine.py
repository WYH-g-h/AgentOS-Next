# core/engine.py
import time
from collections.abc import Mapping
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from core import events as ev
from core.config import get_config as _get_cfg
from core.definitions import keys
from core.logger import log
from core.registry import get


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            b.get("text", "") for b in content
            if isinstance(b, dict) and b.get("type") == "text"
        )
    return str(content or "")


def _extract_reasoning(msg) -> str | None:
    """
    提取 AIMessage 的推理过程。
    优先 llm_provider.extract_reasoning（扩展可覆写）；
    缺失/异常/返回空时回退内核默认（deepseek-reasoner 字段约定）。
    """
    try:
        llm_provider = get(keys.LLM_PROVIDER)
        extract = getattr(llm_provider, "extract_reasoning", None)
        if callable(extract):
            rc = extract(msg)
            if rc:
                return str(rc)
    except Exception as e:
        log.debug(f"  -> ⚠️ [Engine] llm_provider.extract_reasoning 失败，回退内核默认: {e}")
    return _default_extract_reasoning(msg)


def _default_extract_reasoning(msg) -> str | None:
    """内核默认回退：读 additional_kwargs / response_metadata 的 reasoning_content。"""
    try:
        ak = getattr(msg, "additional_kwargs", {}) or {}
        if ak.get("reasoning_content"):
            return str(ak["reasoning_content"])
        rm = getattr(msg, "response_metadata", {}) or {}
        if rm.get("reasoning_content"):
            return str(rm["reasoning_content"])
    except Exception as e:
        log.debug(f"  -> ⚠️ [Engine] 内核默认 reasoning 提取失败: {e}")
    return None


def _extract_finish_summary(tool_call: Mapping[str, Any]) -> str:
    """
    提取终止工具的 summary（用于 UI 展示 finish_task 的总结）。
    优先 tool_provider.extract_finish_summary（契约）；缺失/异常时回退内核默认。
    """
    try:
        tp = get(keys.TOOL_PROVIDER)
        extract = getattr(tp, "extract_finish_summary", None)
        if callable(extract):
            return str(extract(tool_call) or "")
    except Exception as e:
        log.debug(f"  -> ⚠️ [Engine] tool_provider.extract_finish_summary 失败，回退内核默认: {e}")
    # 内核默认回退：finish_task 的 args["summary"]
    if tool_call.get("name") == "finish_task":
        return str((tool_call.get("args") or {}).get("summary", "") or "")
    return ""


def _parse_event(event: dict) -> list[dict]:
    """把 graph.astream 的一个 update event 解析成统一条目列表（stream_trace / _execute 共用）。"""
    out = []
    for node_name, state_update in event.items():
        if not state_update or "messages" not in state_update:
            continue
        msg = state_update["messages"][-1]
        timestamp = time.strftime("%H:%M:%S", time.localtime())

        if node_name == "agent" and isinstance(msg, AIMessage):
            # reasoning 提取：优先 llm_provider.extract_reasoning，缺失时回退内核默认
            rc = _extract_reasoning(msg)
            if rc:
                rc_s = str(rc)[:2000]
                out.append({
                    "item": {"type": "reasoning", "time": timestamp, "desc": "🧠 模型思考过程", "content": rc_s},
                    "event": {"event": ev.REASONING, "data": {"time": timestamp, "content": rc_s}},
                    "ai_content": "",
                    "finish_summary": "",
                })

            if getattr(msg, "tool_calls", []):
                for tc in msg.tool_calls:
                    item = {
                        "type": "tool_call", "time": timestamp,
                        "name": tc["name"], "args": tc["args"],
                        "desc": f"🤖 决定调用工具: {tc['name']}"
                    }
                    out.append({
                        "item": item,
                        "event": {"event": ev.TOOL_CALL, "data": {
                            "name": tc["name"], "args": tc["args"],
                            "time": timestamp, "desc": item["desc"]}},
                        "ai_content": "",
                        "finish_summary": _extract_finish_summary(tc),
                    })
            if msg.content:
                text = _text_of(msg.content)
                if text:
                    item = {"type": "text", "time": timestamp, "desc": "💬 模型直接回答"}
                    out.append({
                        "item": item,
                        "event": {"event": ev.TEXT_DONE, "data": {"time": timestamp, "desc": item["desc"]}},
                        "ai_content": text,
                        "finish_summary": "",
                    })

        elif node_name == "tools":
            content = _text_of(msg.content)
            preview = content[:100] + "..." if len(content) > 100 else content
            item = {
                "type": "tool_result", "time": timestamp,
                "desc": "⚙️ 工具执行完毕", "preview": preview
            }
            out.append({
                "item": item,
                "event": {"event": ev.TOOL_RESULT,
                          "data": {"preview": preview, "time": timestamp, "desc": item["desc"]}},
                "ai_content": "",
                "finish_summary": "",
            })
    return out


class AgentEngine:
    """无实例状态：不持有 graph/memory_store，每次现 get + 降级。"""

    def get_config(self, session_id: str):
        return {
            "configurable": {"thread_id": session_id},
            "recursion_limit": _get_cfg().get("recursion_limit", 60),
        }

    def _get_graph(self):
        return get(keys.GRAPH_BUILDER)

    def _get_memory_store(self):
        try:
            return get(keys.MEMORY_STORE)
        except Exception:
            return None

    def _build_inputs(self, session_id: str, user_input: str) -> dict:
        msgs = [HumanMessage(content=user_input)]
        memory_store = self._get_memory_store()
        if memory_store is None:
            return {"messages": msgs, "steps": 0, "recent_calls": []}

        has_state = False
        try:
            graph = self._get_graph()
            cur = graph.get_state(self.get_config(session_id))
            has_state = bool(cur and cur.values.get("messages"))
        except Exception:
            has_state = False

        if not has_state:
            try:
                old_msgs = memory_store.load_session_history(session_id)
                if old_msgs:
                    msgs = old_msgs + msgs
                    log.info(f"  -> ♻️ [引擎] 从 RuntimeDB 恢复历史 {len(old_msgs)} 条注入 inputs")
            except Exception as e:
                log.warning(f"  ⚠️ [引擎] 恢复历史失败: {e}")

        return {"messages": msgs, "steps": 0, "recent_calls": []}

    @staticmethod
    def _build_human_content(user_input: str, images: list[str] | None = None):
        if not images:
            return user_input
        blocks: list[dict] = []
        if user_input:
            blocks.append({"type": "text", "text": user_input})
        for img in images:
            if not isinstance(img, str) or not img.strip():
                continue
            if img.startswith(("http://", "https://", "data:")):
                url = img
            else:
                url = f"data:image/png;base64,{img}"
            blocks.append({"type": "image_url", "image_url": {"url": url}})
        return blocks

    async def chat(self, session_id: str, user_input: str, images: list[str] | None = None) -> dict:
        config = self.get_config(session_id)
        content = self._build_human_content(user_input, images)
        inputs = self._build_inputs(session_id, content)
        result, _ = await self._execute(config, inputs, collect_trace=False)
        self._save(session_id, result)
        return result

    async def stream_trace(self, session_id: str, user_input: str | None = None,
                           images: list[str] | None = None, resume: dict | None = None):
        graph = self._get_graph()
        config = self.get_config(session_id)

        if resume is not None:
            from langgraph.types import Command
            inputs: Any = Command(resume=resume)
        else:
            content = self._build_human_content(user_input or "", images)
            inputs = self._build_inputs(session_id, content)

        traces = []
        last_ai_content = ""
        last_finish_summary = ""
        saved = False
        status = "done"
        error_text = None

        try:
            async for event in graph.astream(inputs, stream_mode="updates", config=config):
                if "__interrupt__" in event:
                    intr = event["__interrupt__"]
                    payload = intr[0].value if intr else {}
                    yield {"event": ev.APPROVAL_REQUIRED, "data": payload}
                    status = "interrupted"
                    break
                for entry in _parse_event(event):
                    traces.append(entry["item"])
                    if entry["ai_content"]:
                        last_ai_content = entry["ai_content"]
                    if entry["finish_summary"]:
                        last_finish_summary = entry["finish_summary"]
                    yield entry["event"]

        except Exception as e:
            log.error(f"❌ [引擎] 运行崩溃: {e}")
            status = "error"
            error_text = (
                f"\n\n❌ **系统提示：连接大模型失败，请检查您的网络或代理是否开启。**\n"
                f"(错误详情: {str(e)})"
            )
            yield {"event": ev.META, "data": {"status": "error", "traces": traces}}
            yield {"event": ev.TEXT, "data": {"text": error_text}}

        finally:
            if not saved:
                all_messages: list = []
                try:
                    current_state = graph.get_state(config)
                    all_messages = current_state.values.get("messages", []) or []
                except Exception as ge:
                    log.warning(f"⚠️ [引擎] finally 取状态失败: {ge}")

                if status == "done":
                    final_response = last_finish_summary or last_ai_content or "（模型未返回文本内容）"
                elif status == "error":
                    final_response = error_text or ""
                elif status == "interrupted":
                    final_response = last_ai_content or last_finish_summary or "（等待审批）"
                else:
                    final_response = last_finish_summary or last_ai_content or ""

                result = {"status": status, "response": final_response, "all_messages": all_messages}
                self._save(session_id, result)
                saved = True

        if status == "done":
            current_state = graph.get_state(config)
            final_response = last_finish_summary or last_ai_content or "（模型未返回文本内容）"
            yield {"event": ev.META, "data": {"status": "done", "traces": traces}}
            yield {"event": ev.TEXT, "data": {"text": final_response}}
        elif status == "interrupted":
            yield {"event": ev.META, "data": {"status": "interrupted", "traces": traces}}

    async def _execute(self, config, inputs: Any, *, collect_trace: bool = False):
        graph = self._get_graph()
        traces = []
        last_ai_content = ""
        last_finish_summary = ""

        try:
            async for event in graph.astream(inputs, stream_mode="updates", config=config):
                for entry in _parse_event(event):
                    if collect_trace:
                        traces.append(entry["item"])
                    if entry["ai_content"]:
                        last_ai_content = entry["ai_content"]
                    if entry["finish_summary"]:
                        last_finish_summary = entry["finish_summary"]

        except Exception as e:
            log.error(f"❌ [引擎] 运行崩溃: {e}")
            return {
                "status": "error",
                "response": f"\n\n❌ **系统提示：连接大模型失败，请检查您的网络或代理是否开启。**\n(错误详情: {str(e)})",
                "all_messages": [],
            }, traces

        current_state = graph.get_state(config)
        final_response = last_finish_summary or last_ai_content or "（模型未返回文本内容）"
        result = {
            "status": "done",
            "response": final_response,
            "all_messages": current_state.values.get("messages", []),
        }
        return result, traces

    def _save(self, session_id: str, result: dict):
        if result["status"] not in ("done", "interrupted"):
            return
        if not result.get("all_messages"):
            return
        memory_store = self._get_memory_store()
        if memory_store is None:
            return
        try:
            memory_store.save_session_history(session_id, result["all_messages"])
            memory_store.save_execution_trace(session_id, result["all_messages"])
        except Exception as e:
            log.warning(f"⚠️ [引擎] 保存失败: {e}")

    async def resume(self, session_id: str, resume: dict | None = None):
        """恢复挂起的图（审批后调用）。返回结果（非流式）。"""
        config = self.get_config(session_id)
        from langgraph.types import Command
        inputs: Any = Command(resume=resume or {"approval_id": 0})
        result, _ = await self._execute(config, inputs, collect_trace=False)
        self._save(session_id, result)
        return result
