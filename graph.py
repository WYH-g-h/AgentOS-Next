import os
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from langchain_core.messages import ToolMessage, AIMessage
from langgraph.checkpoint.memory import MemorySaver


from core.mcp.mcp_host import get_all_active_tools,ensure_external_tools
from core.context_manager import context_mgr
from config import IS_CLOUD,AGENT_CONF,DANGEROUS_TOOLS


# ==========================================
# 1. 定义 State（全局黑板）
# ==========================================
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    steps: int  # 防死循环计数器
    repeat_count: int


# ==========================================
# 2. 初始化大模型
# ==========================================
USE_CLOUD_MODEL = IS_CLOUD
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")

if USE_CLOUD_MODEL:
    print("  -> 🚀 [系统] 正在使用 DeepSeek 云端大模型")
    llm = ChatOpenAI(
        model="deepseek-chat",
        api_key=DEEPSEEK_API_KEY,
        base_url="https://api.deepseek.com",
        temperature=0.1,
        max_tokens=4096
    )
else:
    print("  -> 💻 [系统] 正在使用本地 Ollama 模型")
    llm = ChatOllama(model="qwen3.5:9b", num_ctx=8192)

# ==========================================
# 3. 节点函数定义
# ==========================================

async def agent_node(state: AgentState):
    print("\n[🤖 主代理] 正在思考...")

    await ensure_external_tools()  # 首次真正加载外部插件

    # 核心变化：在这里现场打包安全的上下文
    safe_messages = context_mgr.pack_for_agent(state["messages"])

    active_tools = get_all_active_tools()
    dynamic_llm = llm.bind_tools(active_tools) if active_tools else llm

    # 用安全打包后的上下文去请求
    response = await dynamic_llm.ainvoke(safe_messages)

    if getattr(response, "tool_calls", []):
        for tc in response.tool_calls:
            print(f"  -> 🎯 决定调用工具: {tc['name']}，参数: {tc['args']}")
    else:
        print(f"  -> 💬 决定直接回答。")

    return {
        "messages": [response],
        "steps": state.get("steps", 0) + 1,
        "repeat_count": state.get("repeat_count", 0),
    }

def _calc_repeat_count(messages) -> int:
    """根据最近两条 AI tool_calls 是否完全相同，返回 2（相同）或 0（不同）。"""
    ai_with_calls = [m for m in messages if isinstance(m, AIMessage) and getattr(m, "tool_calls", None)]
    if len(ai_with_calls) < 2:
        return 0
    a, b = ai_with_calls[-2], ai_with_calls[-1]
    ca = sorted([(tc["name"], str(tc["args"])) for tc in a.tool_calls])
    cb = sorted([(tc["name"], str(tc["args"])) for tc in b.tool_calls])
    return 2 if ca == cb else 0

async def tools_node(state: AgentState):
    print("\n[⚙️ 执行器] 正在执行工具...")
    last_msg = state["messages"][-1]
    outputs = []

    active_tools = get_all_active_tools()
    tool_map = {t.name: t for t in active_tools}

    max_tools = AGENT_CONF["max_tools_per_turn"]
    output_limit = AGENT_CONF["tool_output_limit"]

    actual_tool_calls = last_msg.tool_calls[:max_tools]
    dropped_tool_calls = last_msg.tool_calls[max_tools:]

    # 顺序遍历，严格对齐
    for tool_call in actual_tool_calls:
        tool_name = tool_call["name"]
        tool_id = tool_call["id"]

        if not tool_name or not str(tool_name).strip():
            outputs.append(ToolMessage(
                content="⚠️ 工具名为空，请重新选择要调用的工具。",
                tool_call_id=tool_id
            ))
            continue

        if tool_name in tool_map:
            tool = tool_map[tool_name]
            try:
                result = await tool.ainvoke(tool_call["args"])
                # 拦截超长工具输出，防止单次工具结果撑爆上下文
                if len(str(result)) > output_limit:
                    result = str(result)[:output_limit] + "\n\n...[工具输出过长，已强制截断]..."
            except Exception as e:
                result = f"[工具执行失败] {e}"

            outputs.append(ToolMessage(content=str(result), tool_call_id=tool_id))

        else:
            outputs.append(ToolMessage(content=f"找不到工具: {tool_name}", tool_call_id=tool_id))

    if dropped_tool_calls:
        print(f"  -> ⚠️ [系统] 拦截了 {len(dropped_tool_calls)} 个调用。")
        for tc in dropped_tool_calls:
            outputs.append(ToolMessage(
                content="⚠️ [系统强制拦截] 由于单轮工具调用过多，此工具未执行。请重新规划并精简你的步骤。",
                tool_call_id=tc["id"]
            ))

    return {"messages": outputs, "repeat_count": _calc_repeat_count(state["messages"] + outputs)}

def approval_node(state: AgentState):
    """空节点：仅用于让图在 interrupt_before 处挂起，等待人类审批。"""
    print("\n[⏸️ 审批节点] 图已挂起，等待前端人类审批...")
    return {}


def should_continue(state: AgentState):
    messages = state["messages"]
    last_msg = messages[-1]
    current_steps = state.get("steps", 0)
    repeat_count = state.get("repeat_count", 0)

    # 1. 步数硬限制
    if current_steps > 15:
        print("⚠️ [系统] 触发最大步数限制，强制停止。")
        return "end"

    if getattr(last_msg, "tool_calls", []):
        # 2. 防复读机（允许失败重试 1 次，重复达 2 次才杀）
        if len(messages) >= 3:
            prev_tool_call_msg = None
            for i in range(len(messages) - 2, -1, -1):
                if isinstance(messages[i], AIMessage) and getattr(messages[i], "tool_calls", None):
                    prev_tool_call_msg = messages[i]
                    break

            if prev_tool_call_msg:
                curr_calls = sorted([(tc["name"], str(tc["args"])) for tc in last_msg.tool_calls])
                prev_calls = sorted([(tc["name"], str(tc["args"])) for tc in prev_tool_call_msg.tool_calls])

                if curr_calls == prev_calls:
                    if repeat_count >= 2:
                        print("⚠️ [系统] 重复调用相同工具/参数已达 2 次，强制停止。")
                        return "end"
                    print("  -> 🔁 [系统] 检测到重复调用，本次放行（已重复 %d 次）。" % repeat_count)

        # 3. 高危优先级最高
        has_dangerous = any(tc["name"] in DANGEROUS_TOOLS for tc in last_msg.tool_calls)
        has_finish = any(tc["name"] == "finish_task" for tc in last_msg.tool_calls)

        if has_dangerous:
            return "need_approval"
        if has_finish:
            return "end"

        return "continue"

    if last_msg.content:
        return "end"

    print("⚠️ [系统] 模型既没有调用工具，也没有输出文本，强制结束。")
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