import json
import os
import asyncio
import uuid
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage, AIMessage
from langgraph.checkpoint.memory import MemorySaver


from core.mcp.mcp_host import get_all_active_tools
from core.context_manager import context_mgr
from config import IS_CLOUD


# ==========================================
# 1. 定义 State（全局黑板）
# ==========================================
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    final_messages: list  # 大管家打包好的上下文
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

    return {"messages": [response]}


async def tools_node(state: AgentState):
    print("\n[⚙️ 执行器] 正在执行工具...")
    last_msg = state["messages"][-1]
    outputs = []

    active_tools = get_all_active_tools()
    tool_map = {t.name: t for t in active_tools}

    # 顺序遍历，严格对齐
    for tool_call in last_msg.tool_calls:
        tool_name = tool_call["name"]
        tool_id = tool_call["id"]

        if tool_name in tool_map:
            tool = tool_map[tool_name]
            try:
                result = await tool.ainvoke(tool_call["args"])
            except Exception as e:
                result = f"[工具执行失败] {e}"

            outputs.append(ToolMessage(content=str(result), tool_call_id=tool_id))

        else:
            outputs.append(ToolMessage(content=f"找不到工具: {tool_name}", tool_call_id=tool_id))

    return {"messages": outputs}

def approval_node(state: AgentState):
    """这是一个空节点，它的唯一作用就是让图在这里停下，等待人类确认"""
    print("\n[⏸️ 审批节点] 图已挂起，等待前端人类审批...")
    return state


def should_continue(state: AgentState):
    last_msg = state["messages"][-1]

    if state.get("steps", 0) > 15:
        return "end"

    if getattr(last_msg, "tool_calls", []):
        # 定义高危工具
        DANGEROUS_TOOLS = ["run_shell", "mcp_install_plugin"]

        for tc in last_msg.tool_calls:
            if tc["name"] == "finish_task":
                return "end"
            # 如果命中高危工具，去审批节点
            if tc["name"] in DANGEROUS_TOOLS:
                return "need_approval"

        return "continue"
    if last_msg.content and not getattr(last_msg, "tool_calls", None):
        return "end"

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