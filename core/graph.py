# core/graph.py
import asyncio
import time
from typing import Annotated, TypedDict

from langchain_core.messages import ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt

from core.config import get_config
from core.definitions import keys
from core.definitions.llm_provider import LLMProviderProtocol
from core.definitions.tool_provider import ToolProviderProtocol
from core.logger import log
from core.registry import Events, get, trigger_hook


class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    steps: int
    finished: bool
    recent_calls: list


def _is_retryable_error(e: Exception) -> bool:
    """
    判断异常是否可重试：优先异常类型，fallback 字符串匹配。
    覆盖 httpx 传输层异常 + openai API 异常（Timeout/Connection/RateLimit/5xx）。
    """
    try:
        import httpx
        if isinstance(e, (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError)):
            return True
    except Exception:
        pass
    try:
        import openai
        if isinstance(e, (openai.APITimeoutError, openai.APIConnectionError,
                          openai.RateLimitError, openai.InternalServerError)):
            return True
        if isinstance(e, openai.APIStatusError):
            return getattr(e, "status_code", 0) in (429, 500, 502, 503, 504)
    except Exception:
        pass
    err_str = str(e).lower()
    return any(k in err_str for k in (
        "timeout", "timed out", "connection", "503", "502", "429",
        "rate limit", "temporarily", "overloaded", "service unavailable"
    ))


async def _ainvoke_with_retry(llm, messages, max_retries: int = 3):
    last_exc: BaseException | None = None
    for attempt in range(max_retries):
        try:
            return await llm.ainvoke(messages)
        except Exception as e:
            last_exc = e
            if not _is_retryable_error(e) or attempt == max_retries - 1:
                raise
            wait = 2 ** attempt
            log.warning(
                f"  -> ⚠️ [LLM] 调用失败（{type(e).__name__}: {e}），"
                f"{wait}s 后重试（{attempt + 1}/{max_retries - 1}）"
            )
            await asyncio.sleep(wait)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("_ainvoke_with_retry: 重试耗尽但无异常记录")


def _default_repeat_signature(tool_name: str, args: dict) -> str:
    """内核默认回退：全参数 md5。扩展可通过 ToolProvider.repeat_signature 覆盖。"""
    import hashlib as _hl
    import json as _json
    try:
        _s = _json.dumps(args, ensure_ascii=False, sort_keys=True)
        return f"{tool_name}::{_hl.md5(_s.encode('utf-8')).hexdigest()[:12]}"
    except Exception:
        return f"{tool_name}::{str(args)[:80]}"


def build_react_graph():
    async def agent_node(state: AgentState):
        log.info("\n[🤖 主代理] 正在思考...")
        await trigger_hook(Events.BEFORE_LLM, state=state)

        # context.packer 可选（缺失=原样 messages）
        safe_messages = state['messages']
        try:
            packer = get(keys.CONTEXT_PACKER)
            safe_messages = packer(state['messages'])
        except Exception as e:
            log.debug(f"  -> ⚠️ [Graph] context.packer 失败，原样 messages: {e}")

        # tool.provider 可选（缺失=纯聊天不绑工具）
        active_tools = []
        try:
            tool_provider = get(keys.TOOL_PROVIDER, expect=ToolProviderProtocol)
            active_tools = await tool_provider.get_tools()
        except Exception as e:
            log.debug(f"  -> ⚠️ [Graph] tool.provider 缺失/失败，纯聊天不绑工具: {e}")
            active_tools = []

        llm_provider = get(keys.LLM_PROVIDER, expect=LLMProviderProtocol)
        llm = llm_provider.get()
        dynamic_llm = llm.bind_tools(active_tools) if active_tools else llm

        response = await _ainvoke_with_retry(dynamic_llm, safe_messages)
        await trigger_hook(Events.AFTER_LLM, response=response, state=state)

        if getattr(response, "tool_calls", []):
            for tc in response.tool_calls:
                log.info(f"  -> 🎯 决定调用工具: {tc['name']}，参数: {tc['args']}")
        else:
            log.info("  -> 💬 决定直接回答。")

        return {"messages": [response], "steps": state.get("steps", 0) + 1}

    async def tools_node(state: AgentState):
        log.info("\n[⚙️ 执行器] 正在执行工具...")
        last_msg = state["messages"][-1]

        tool_map = {}
        repeat_sig = None
        is_terminal = None
        try:
            tool_provider = get(keys.TOOL_PROVIDER, expect=ToolProviderProtocol)
            active_tools = tool_provider.get_tools_cached()
            tool_map = {t.name: t for t in active_tools}
            repeat_sig = getattr(tool_provider, "repeat_signature", None)
            is_terminal = getattr(tool_provider, "is_terminal_tool", None)
        except Exception:
            tool_map = {}

        _cfg = get_config()
        max_tools = _cfg.get("max_tools_per_turn", 15)
        output_limit = _cfg.get("tool_output_limit", 15000)

        actual_tool_calls = last_msg.tool_calls[:max_tools]
        dropped_tool_calls = last_msg.tool_calls[max_tools:]

        # ---- 审批预检：串行跑 before_tool（不执行工具），有 NEEDS_APPROVAL → interrupt 挂起 ----
        pending_items = []
        for tc in actual_tool_calls:
            tc_name = tc.get("name")
            tc_args = tc.get("args") or {}
            if not tc_name or not str(tc_name).strip():
                continue
            try:
                r = await trigger_hook(
                    Events.BEFORE_TOOL, tool_name=tc_name, args=tc_args, fail_closed=True
                )
            except Exception as e:
                log.warning(f"  -> ⚠️ [预检] before_tool 异常: {e}")
                r = None
            if r and "NEEDS_APPROVAL" in str(r):
                import re as _re
                m = _re.search(r"id=(\d+)", str(r))
                approval_id = int(m.group(1)) if m else None
                pending_items.append({
                    "approval_id": approval_id,
                    "tool": tc_name,
                    "args": tc_args,
                    "reason": str(r),
                })

        if pending_items:
            log.info(f"  -> ⏳ [审批] {len(pending_items)} 个工具需人工审批，图挂起（interrupt）")
            interrupt({"type": "approval", "items": pending_items})

        prev_calls = list(state.get("recent_calls") or [])
        REPEAT_THRESHOLD = 3

        async def _run_one(tool_call):
            tool_name = tool_call["name"]
            tool_id = tool_call["id"]
            args = tool_call["args"]

            _terminal = (
                is_terminal(tool_name) if callable(is_terminal) else (tool_name == "finish_task")
            ) if tool_name else False

            if not tool_name or not str(tool_name).strip():
                return ToolMessage(content="⚠️ 工具名为空，请重新选择要调用的工具。", tool_call_id=tool_id), False, None

            if callable(repeat_sig):
                sig = repeat_sig(tool_name, args)
            else:
                sig = _default_repeat_signature(tool_name, args)

            tail = prev_calls[-(REPEAT_THRESHOLD - 1):]
            if len(tail) == REPEAT_THRESHOLD - 1 and all(x == sig for x in tail):
                log.warning(f"  -> 🛑 [重复检测] {tool_name}（{sig}）连续第 {REPEAT_THRESHOLD} 次相似调用，拦截")
                return ToolMessage(
                    content=(
                        f"⚠️ [系统拦截] 检测到连续 {REPEAT_THRESHOLD} 次调用同类工具且结构相同"
                        f"（{sig}，只是参数细节在变）。这可能是无效重试。请换策略（换端点/换工具/换思路）"
                        f"或直接向用户说明当前进展，不要继续微调参数重试。"
                    ),
                    tool_call_id=tool_id
                ), False, sig

            intercept_result = await trigger_hook(
                Events.BEFORE_TOOL, tool_name=tool_name, args=args, fail_closed=True
            )
            if intercept_result:
                if "NEEDS_APPROVAL" in str(intercept_result):
                    log.info(f"  -> ⏳ [审批] {tool_name} 等待人工审批")
                    return ToolMessage(
                        content=f"⏳ 该工具调用需要人工审批，已提交审批请求。请等待用户决策后重试（或先向用户说明）。\n{intercept_result}",
                        tool_call_id=tool_id,
                    ), _terminal, sig
                log.warning(f"  -> 🛡️ [钩子拦截] {tool_name}: {intercept_result}")
                # 拦截后也触发 AFTER_TOOL（让扩展层消费 once；幂等）
                await trigger_hook(Events.AFTER_TOOL, tool_name=tool_name, args=args,
                                   result=str(intercept_result), collect=True)
                return ToolMessage(content=str(intercept_result), tool_call_id=tool_id), _terminal, sig

            if tool_name in tool_map:
                tool = tool_map[tool_name]
                t0 = time.time()
                try:
                    result = await tool.ainvoke(args)
                    result_str = str(result)
                    if len(result_str) > output_limit:
                        result_str = result_str[:output_limit] + "\n\n...[工具输出过长，已强制截断]..."
                    await trigger_hook(Events.AFTER_TOOL, tool_name=tool_name, args=args, result=result_str, collect=True)
                    formatted_result = f"✅ 执行成功:\n{result_str}"
                except Exception as e:
                    await trigger_hook(Events.ON_TOOL_ERROR, tool_name=tool_name, error=str(e), collect=True)
                    log.error(f"  -> ❌ [工具执行失败] {tool_name}: {e}")
                    # 失败也触发 AFTER_TOOL（消费 once，幂等）
                    await trigger_hook(Events.AFTER_TOOL, tool_name=tool_name, args=args,
                                       result=f"❌ {str(e)}", collect=True)
                    formatted_result = f"❌ [工具执行失败] {str(e)}"

                duration = time.time() - t0
                log.info(f"  -> ⏱️ {tool_name} 执行耗时 {duration:.2f}s")
                return ToolMessage(content=formatted_result, tool_call_id=tool_id), _terminal, sig
            else:
                return ToolMessage(content=f"找不到工具: {tool_name}", tool_call_id=tool_id), _terminal, sig

        results = await asyncio.gather(*[_run_one(tc) for tc in actual_tool_calls])
        outputs = [msg for msg, _, _ in results]
        finished = any(f for _, f, _ in results)
        new_sigs = [s for _, _, s in results if s]

        if dropped_tool_calls:
            log.warning(f"  -> ⚠️ [系统] 拦截了 {len(dropped_tool_calls)} 个调用。")
            for tc in dropped_tool_calls:
                outputs.append(ToolMessage(
                    content="⚠️ [系统强制拦截] 由于单轮工具调用过多，此工具未执行。请重新规划并精简你的步骤。",
                    tool_call_id=tc["id"]
                ))

        updated_calls = (prev_calls + new_sigs)[-6:]
        return {"messages": outputs, "finished": finished, "recent_calls": updated_calls}

    def should_continue(state: AgentState):
        messages = state["messages"]
        last_msg = messages[-1]
        current_steps = state.get("steps", 0)
        _max_steps = get_config().get("max_agent_steps", 25)
        if current_steps > _max_steps:
            log.warning(f"⚠️ [系统] 触发最大步数限制（{_max_steps}），强制停止。")
            return "end"
        if getattr(last_msg, "tool_calls", []):
            return "continue"
        if last_msg.content:
            return "end"
        log.warning("⚠️ [系统] 模型既没有调用工具，也没有输出文本，强制结束。")
        return "end"

    def after_tools(state: AgentState):
        if state.get("finished"):
            log.info("  -> ✅ [系统] finish_task 已执行，任务闭环结束。")
            return "end"
        return "continue"

    workflow = StateGraph(AgentState)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tools_node)
    workflow.add_edge(START, "agent")
    workflow.add_conditional_edges("agent", should_continue, {"continue": "tools", "end": END})
    workflow.add_conditional_edges("tools", after_tools, {"continue": "agent", "end": END})

    def _build_checkpointer():
        """
        构造图状态 checkpointer：SqliteSaver（同步）+ 异步方法桥接（子类覆写 aget_tuple 等，
        用 asyncio.to_thread 委托同步方法）→ 兼容 graph.astream（异步）。
        失败回退 MemorySaver。
        """
        try:
            import os
            import sqlite3

            from langgraph.checkpoint.sqlite import SqliteSaver

            from core.definitions import keys as _keys
            from core.registry import get as _get

            class AsyncCompatSqliteSaver(SqliteSaver):
                async def aget_tuple(self, config):
                    return await asyncio.to_thread(self.get_tuple, config)

                async def alist(self, config, *, filter=None, before=None, limit=None):
                    return await asyncio.to_thread(
                        lambda: list(self.list(config, filter=filter, before=before, limit=limit))
                    )

                async def aput(self, config, checkpoint, metadata, new_versions):
                    return await asyncio.to_thread(
                        self.put, config, checkpoint, metadata, new_versions
                    )

                async def aput_writes(self, config, writes, task_id):
                    return await asyncio.to_thread(self.put_writes, config, writes, task_id)

            paths = _get(_keys.PATHS)
            os.makedirs(paths.runtime_dir, exist_ok=True)
            ckpt_path = os.path.join(paths.runtime_dir, "checkpoints.db")
            conn = sqlite3.connect(ckpt_path, check_same_thread=False)
            return AsyncCompatSqliteSaver(conn)
        except Exception as e:
            log.warning(f"  -> ⚠️ [Graph] SqliteSaver 不可用，回退 MemorySaver: {e}")
            return MemorySaver()

    checkpointer = _build_checkpointer()
    app = workflow.compile(checkpointer=checkpointer)
    return app
