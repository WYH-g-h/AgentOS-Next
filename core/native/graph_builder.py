# core/native/graph_builder.py
import time
import asyncio
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_core.messages import ToolMessage, AIMessage
from langgraph.checkpoint.memory import MemorySaver

from core.registry import get, trigger_hook, Events
from core.logger import log
from core.native.config import NATIVE_CONF, MAX_AGENT_STEPS
from core.definitions.llm import LLMProtocol
from core.definitions.tool_provider import ToolProviderProtocol


class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    steps: int
    finished: bool


async def _ainvoke_with_retry(llm, messages, max_retries: int = 3):
    """LLM 调用 transient error 指数退避重试。"""
    last_exc = None
    for attempt in range(max_retries):
        try:
            return await llm.ainvoke(messages)
        except Exception as e:
            last_exc = e
            err_str = str(e).lower()
            retryable = any(k in err_str for k in (
                "timeout", "timed out", "connection", "503", "502", "429",
                "rate limit", "temporarily", "overloaded", "service unavailable"
            ))
            if not retryable or attempt == max_retries - 1:
                raise
            wait = 2 ** attempt  # 1s, 2s
            log.warning(
                f"  -> ⚠️ [LLM] 调用失败（{type(e).__name__}: {e}），"
                f"{wait}s 后重试（{attempt + 1}/{max_retries - 1}）"
            )
            await asyncio.sleep(wait)
    raise last_exc


def build_react_graph():
    async def agent_node(state: AgentState):
        log.info("\n[🤖 主代理] 正在思考...")

        await trigger_hook(Events.BEFORE_LLM, state=state)

        packer = get('context.packer')
        safe_messages = packer(state['messages'])

        tool_provider: ToolProviderProtocol = get('tool.provider', expect=ToolProviderProtocol)
        active_tools = await tool_provider.get_tools()

        llm: LLMProtocol = get('llm.base', expect=LLMProtocol)
        dynamic_llm = llm.bind_tools(active_tools) if active_tools else llm

        response = await _ainvoke_with_retry(dynamic_llm, safe_messages)

        await trigger_hook(Events.AFTER_LLM, response=response, state=state)

        if getattr(response, "tool_calls", []):
            for tc in response.tool_calls:
                log.info(f"  -> 🎯 决定调用工具: {tc['name']}，参数: {tc['args']}")
        else:
            log.info("  -> 💬 决定直接回答。")

        return {
            "messages": [response],
            "steps": state.get("steps", 0) + 1,
        }

    async def tools_node(state: AgentState):
        log.info("\n[⚙️ 执行器] 正在执行工具...")
        last_msg = state["messages"][-1]

        tool_provider: ToolProviderProtocol = get("tool.provider", expect=ToolProviderProtocol)
        active_tools = await tool_provider.get_tools()
        tool_map = {t.name: t for t in active_tools}

        max_tools = NATIVE_CONF["max_tools_per_turn"]
        output_limit = NATIVE_CONF["tool_output_limit"]

        actual_tool_calls = last_msg.tool_calls[:max_tools]
        dropped_tool_calls = last_msg.tool_calls[max_tools:]

        async def _run_one(tool_call):
            tool_name = tool_call["name"]
            tool_id = tool_call["id"]
            args = tool_call["args"]

            if not tool_name or not str(tool_name).strip():
                return ToolMessage(
                    content="⚠️ 工具名为空，请重新选择要调用的工具。",
                    tool_call_id=tool_id
                ), False

            intercept_result = await trigger_hook(
                Events.BEFORE_TOOL, tool_name=tool_name, args=args, fail_closed=True
            )

            if intercept_result:
                log.warning(f"  -> 🛡️ [钩子拦截] {tool_name}: {intercept_result}")
                return ToolMessage(content=str(intercept_result), tool_call_id=tool_id), (tool_name == "finish_task")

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
                    formatted_result = f"❌ [工具执行失败] {str(e)}"

                duration = time.time() - t0
                log.info(f"  -> ⏱️ {tool_name} 执行耗时 {duration:.2f}s")
                return ToolMessage(content=formatted_result, tool_call_id=tool_id), (tool_name == "finish_task")
            else:
                return ToolMessage(content=f"找不到工具: {tool_name}", tool_call_id=tool_id), (tool_name == "finish_task")

        results = await asyncio.gather(*[_run_one(tc) for tc in actual_tool_calls])
        outputs = [msg for msg, _ in results]
        finished = any(f for _, f in results)

        if dropped_tool_calls:
            log.warning(f"  -> ⚠️ [系统] 拦截了 {len(dropped_tool_calls)} 个调用。")
            for tc in dropped_tool_calls:
                outputs.append(ToolMessage(
                    content="⚠️ [系统强制拦截] 由于单轮工具调用过多，此工具未执行。请重新规划并精简你的步骤。",
                    tool_call_id=tc["id"]
                ))

        return {"messages": outputs, "finished": finished}

    def should_continue(state: AgentState):
        messages = state["messages"]
        last_msg = messages[-1]
        current_steps = state.get("steps", 0)

        if current_steps > MAX_AGENT_STEPS:
            log.warning(f"⚠️ [系统] 触发最大步数限制（{MAX_AGENT_STEPS}），强制停止。")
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

    # ==========================================
    # 构建图
    # ==========================================
    workflow = StateGraph(AgentState)

    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tools_node)

    workflow.add_edge(START, "agent")

    workflow.add_conditional_edges(
        "agent", should_continue,
        {
            "continue": "tools",
            "end": END,
        }
    )

    workflow.add_conditional_edges(
        "tools", after_tools,
        {
            "continue": "agent",
            "end": END,
        }
    )

    memory = MemorySaver()
    app = workflow.compile(checkpointer=memory)

    return app