from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_core.messages import ToolMessage, AIMessage
from langgraph.checkpoint.memory import MemorySaver
from core.registry import get,trigger_hook,Events
from core.logger import log
from core.native.config import NATIVE_CONF, DANGEROUS_TOOLS, MAX_AGENT_STEPS

class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    steps: int  # 防死循环计数器
    repeat_count: int
    approval_reason: str


def build_react_graph():
    async def agent_node(state: AgentState):
        log.info("\n[🤖 主代理] 正在思考...")

        # 埋点 1：模型思考前
        await trigger_hook(Events.BEFORE_LLM, state=state)

        external_loader = get("tool.external_loader")
        await external_loader()  # 首次真正加载外部插件

        packer=get('context.packer')
        safe_messages = packer(state['messages'])

        active_tools=get('tool.provider')

        llm = get('llm.base')
        dynamic_llm = llm.bind_tools(active_tools) if active_tools else llm

        # 用安全打包后的上下文去请求
        response = await dynamic_llm.ainvoke(safe_messages)
        log.info(f"  -> [调试] 模型返回 content 前 120 字: {repr((response.content or '')[:120])}")

        # 埋点 2：模型回答后，图走向判断前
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

    def _calc_repeat_count(messages) -> int:
        """
        防死循环：
        - 最近两次 AI tool_calls 完全相同 → 返回 2
        - 同工具名（不看 args）且最近两条 ToolMessage 都是拦截/失败 → 也返回 2
          （防止模型“换个写法绕过沙箱”陷入循环）
        """
        ai_with_calls = [m for m in messages if isinstance(m, AIMessage) and getattr(m, "tool_calls", None)]
        if len(ai_with_calls) < 2:
            return 0
        a, b = ai_with_calls[-2], ai_with_calls[-1]

        ca = sorted([(tc["name"], str(tc["args"])) for tc in a.tool_calls])
        cb = sorted([(tc["name"], str(tc["args"])) for tc in b.tool_calls])
        if ca == cb:
            return 2

        # 同工具名 + 最近两条工具结果都是拦截/失败 → 视为复读
        same_tool_names = (
                len(ca) == len(cb)
                and len(ca) > 0
                and all(x[0] == y[0] for x, y in zip(ca, cb))
        )
        if same_tool_names:
            recent_tools = [m for m in messages if isinstance(m, ToolMessage)][-2:]
            if len(recent_tools) == 2 and all(
                    ("拦截" in str(m.content)) or ("拒绝" in str(m.content)) or ("❌" in str(m.content))
                    for m in recent_tools
            ):
                return 2

        return 0

    async def tools_node(state: AgentState):
        log.info("\n[⚙️ 执行器] 正在执行工具...")
        last_msg = state["messages"][-1]
        outputs = []

        # 1. 获取工具列表
        active_tools = get("tool.provider")
        tool_map = {t.name: t for t in active_tools}

        max_tools = NATIVE_CONF["max_tools_per_turn"]
        output_limit = NATIVE_CONF["tool_output_limit"]

        actual_tool_calls = last_msg.tool_calls[:max_tools]
        dropped_tool_calls = last_msg.tool_calls[max_tools:]

        # 2. 顺序遍历执行
        for tool_call in actual_tool_calls:
            tool_name = tool_call["name"]
            tool_id = tool_call["id"]
            args = tool_call["args"]

            # 空工具名校验
            if not tool_name or not str(tool_name).strip():
                outputs.append(ToolMessage(
                    content="⚠️ 工具名为空，请重新选择要调用的工具。",
                    tool_call_id=tool_id
                ))
                continue

            # ==========================================
            # 核心 1：触发前置钩子（包含原生沙箱与凭证注入）
            # ==========================================
            # 如果任何一个钩子（如沙箱）返回了拦截字符串，或者对 args 进行了修改（如注入 Token），都在这一步完成。
            intercept_result = await trigger_hook(Events.BEFORE_TOOL, tool_name=tool_name, args=args)

            if intercept_result:
                # 只要拦截结果不是 None，直接阻断，不再执行工具
                log.warning(f"  -> 🛡️ [钩子拦截] {tool_name}: {intercept_result}")
                outputs.append(ToolMessage(content=str(intercept_result), tool_call_id=tool_id))
                continue

            # ==========================================
            # 核心 2：工具执行与后置钩子
            # ==========================================
            if tool_name in tool_map:
                tool = tool_map[tool_name]
                try:
                    # 执行工具（此时 args 已经是经过前置钩子处理后的安全参数）
                    result = await tool.ainvoke(args)
                    result_str = str(result)

                    # 长度截断防爆
                    if len(result_str) > output_limit:
                        result_str = result_str[:output_limit] + "\n\n...[工具输出过长，已强制截断]..."

                    # 触发后置钩子（可用于格式化、日志审计、脱敏等）
                    await trigger_hook(Events.AFTER_TOOL, tool_name=tool_name, args=args, result=result_str, collect=True)

                    # 给模型返回标准格式的结果（如果你有专门的 format 钩子，这里可以直接返回 result_str）
                    formatted_result = f"✅ 执行成功:\n{result_str}"

                except Exception as e:
                    # 触发异常钩子
                    await trigger_hook(Events.ON_TOOL_ERROR, tool_name=tool_name, error=str(e), collect=True)
                    log.error(f"  -> ❌ [工具执行失败] {tool_name}: {e}")
                    formatted_result = f"❌ [工具执行失败] {str(e)}"

                outputs.append(ToolMessage(content=formatted_result, tool_call_id=tool_id))

            else:
                outputs.append(ToolMessage(content=f"找不到工具: {tool_name}", tool_call_id=tool_id))

        # ==========================================
        # 3. 处理被系统强行截断的调用
        # ==========================================
        if dropped_tool_calls:
            log.warning(f"  -> ⚠️ [系统] 拦截了 {len(dropped_tool_calls)} 个调用。")
            for tc in dropped_tool_calls:
                outputs.append(ToolMessage(
                    content="⚠️ [系统强制拦截] 由于单轮工具调用过多，此工具未执行。请重新规划并精简你的步骤。",
                    tool_call_id=tc["id"]
                ))

        # 返回执行结果和防死循环计数
        return {"messages": outputs,
                "repeat_count": _calc_repeat_count(state["messages"] + outputs)
                }

    def approval_node(state: AgentState):
        policy = get("system.approval_policy")
        _, reason = policy.needs_approval(state)
        log.info(f"\n[⏸️ 审批节点] 图已挂起，审批原因: {reason or '未知'}")
        return {}

    def should_continue(state: AgentState):
        messages = state["messages"]
        last_msg = messages[-1]
        current_steps = state.get("steps", 0)
        repeat_count = state.get("repeat_count", 0)

        if current_steps > MAX_AGENT_STEPS:
            log.warning(f"⚠️ [系统] 触发最大步数限制（{MAX_AGENT_STEPS}），强制停止。")
            return "end"

        if getattr(last_msg, "tool_calls", []):
            has_finish = any(tc["name"] == "finish_task" for tc in last_msg.tool_calls)
            if has_finish:
                return "end"  # finish_task 直接结束，不看 repeat_count

            if repeat_count >= 2:
                log.warning("⚠️ [系统] 检测到复读机，强制停止。")
                return "end"

            policy = get("system.approval_policy")
            need, _reason = policy.needs_approval(state)
            if need:
                return "need_approval"
            return "continue"

        if last_msg.content:
            return "end"

        log.warning("⚠️ [系统] 模型既没有调用工具，也没有输出文本，强制结束。")
        return "end"


    # ==========================================
    # 4. 构建图
    # ==========================================
    workflow = StateGraph(AgentState)

    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tools_node)
    workflow.add_node("approval", approval_node)

    workflow.add_edge(START, "agent")


    workflow.add_conditional_edges(
        "agent", should_continue,
        {
            "continue": "tools",
            "end": END,
            "need_approval": "approval"
        }
    )
    workflow.add_edge("approval", "tools")
    workflow.add_edge("tools", "agent")

    memory = MemorySaver()
    # 编译图
    app = workflow.compile(
        checkpointer=memory,
        interrupt_before=["approval"]
    )

    return app