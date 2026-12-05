import os
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from langchain_core.messages import ToolMessage, AIMessage
from langgraph.checkpoint.memory import MemorySaver


from core.mcp.mcp_host import get_all_active_tools
from core.context_manager import context_mgr
from config import IS_CLOUD,AGENT_CONF


# ==========================================
# 1. 定义 State（全局黑板）
# ==========================================
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    steps: int  # 防死循环计数器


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
        "steps": state.get("steps", 0) + 1
    }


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

    return {"messages": outputs}

def approval_node(state: AgentState):
    """这是一个空节点，它的唯一作用就是让图在这里停下，等待人类确认"""
    print("\n[⏸️ 审批节点] 图已挂起，等待前端人类审批...")
    return state


def should_continue(state: AgentState):
    messages = state["messages"]
    last_msg = messages[-1]
    current_steps = state.get("steps", 0)

    # 1. 步数硬限制（防死循环兜底）
    if current_steps > 15:
        print("⚠️ [系统] 触发最大步数限制，强制停止。")
        return "end"

    # 2. 如果有工具调用请求
    if getattr(last_msg, "tool_calls", []):
        DANGEROUS_TOOLS = ["run_shell",
                           "mcp_install_plugin",
                           "python_execute",
                            "call_api",
                            ]

        # 3. 防复读机：全局往前找最近一次工具调用，比对是否完全一样
        if len(messages) >= 3:
            prev_tool_call_msg = None
            for msg in reversed(messages[:-1]):
                if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                    prev_tool_call_msg = msg
                    break

            if prev_tool_call_msg:
                # 排序后比对，防止工具调用的顺序不同导致误判
                curr_calls = sorted([(tc["name"], str(tc["args"])) for tc in last_msg.tool_calls])
                prev_calls = sorted([(tc["name"], str(tc["args"])) for tc in prev_tool_call_msg.tool_calls])

                if curr_calls == prev_calls:
                    print("⚠️ [系统] 检测到重复调用相同的工具和参数，触发防死循环拦截！")
                    return "end"

        # 4. 判断是否需要审批或结束（优先级：高危 > 结束 > 继续）
        has_dangerous = any(tc["name"] in DANGEROUS_TOOLS for tc in last_msg.tool_calls)
        has_finish = any(tc["name"] == "finish_task" for tc in last_msg.tool_calls)

        if has_dangerous:
            return "need_approval"
        if has_finish:
            return "end"

        return "continue"

    # 5. 如果模型没有调工具，直接输出了文本，直接结束
    if last_msg.content:
        return "end"

    # 6. 兜底（比如空回复）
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