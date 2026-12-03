import json
import os
import asyncio
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage, AIMessage
from langgraph.checkpoint.memory import MemorySaver


from core.mcp.mcp_host import get_all_active_tools
from core.context_manager import context_mgr
from core.skill_router import skill_router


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
USE_CLOUD_MODEL = os.environ.get("USE_CLOUD_MODEL", "true").lower() == "true"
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
def manager_node(state: AgentState):
    print("\n[🧹 大管家] 正在打包上下文...")

    # 提取最新的用户提问
    user_query = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_query = msg.content
            break
    if not user_query:
        user_query = "请根据之前的上下文继续执行。"

    # 获取技能列表（渐进式披露的第一层）
    skills_prompt = skill_router.get_metadata_prompt()

    # 调用大管家打包完整系统提示词（包含了记忆架构、技能、核心规则）
    final_msgs = context_mgr.pack_context(
        messages=state["messages"],
        user_query=user_query,
        skills_prompt=skills_prompt
    )

    return {
        "final_messages": final_msgs,
        "steps": state.get("steps", 0) + 1,
    }


def agent_node(state: AgentState):
    print("\n[🤖 主代理] 正在思考...")
    active_tools = get_all_active_tools()
    dynamic_llm = llm.bind_tools(active_tools) if active_tools else llm
    response = dynamic_llm.invoke(state["final_messages"])

    if getattr(response, "tool_calls", []):
        for tc in response.tool_calls:
            print(f"  -> 🎯 决定调用工具: {tc['name']}，参数: {tc['args']}")
            if tc["name"] == "finish_task":
                print(f"\n🏁 [大结局] 模型宣布任务结束：{tc['args'].get('summary')}")
    else:
        print(f"  -> 💬 决定直接回答。")
        if response.content:
            response.tool_calls = [{
                "name": "finish_task",
                "args": {"summary": response.content},
                "id": "auto_finish_123"
            }]

    return {"messages": [response]}


def tools_node(state: AgentState):
    print("\n[⚙️ 执行器] 正在执行工具...")
    last_msg = state["messages"][-1]
    outputs = []

    active_tools = get_all_active_tools()
    tool_map = {t.name: t for t in active_tools}
    executed_signatures = set()

    for tool_call in last_msg.tool_calls:
        tool_name = tool_call["name"]
        signature = f"{tool_name}_{json.dumps(tool_call['args'], sort_keys=True)}"
        if signature in executed_signatures:
            continue
        executed_signatures.add(signature)

        if tool_name in tool_map:
            tool = tool_map[tool_name]

            # 兼容同步与异步工具
            try:
                result = tool.invoke(tool_call["args"])
            except NotImplementedError:
                try:
                    result = asyncio.run(tool.ainvoke(tool_call["args"]))
                except Exception as e:
                    result = f"[异步执行失败] {e}"
            except Exception as e:
                result = f"[工具执行失败] {e}"

            outputs.append(ToolMessage(content=str(result), tool_call_id=tool_call["id"]))

            # 处理 ask_user 的暂停逻辑
            if tool_name == "ask_user":
                print("  -> ⏸️ [系统] 检测到 ask_user，挂起当前图，等待用户回复。")
                outputs.append(AIMessage(
                    content=f"【等待用户回复】{result}",
                    tool_calls=[{"name": "finish_task", "args": {"summary": result}, "id": "ask_pause"}]
                ))
                return {"messages": outputs}

            # 处理工具失败的熔断提示
            if "失败" in str(result) or "报错" in str(result) or "超时" in str(result):
                print(f"  -> ⚠️ 检测到工具失败，强制中止后续重试。")
                outputs[-1].content += "\n\n【⚠️ 系统强制指令】：该工具已执行失败或超时，请立刻停止重试！直接向用户报告失败原因，并调用 finish_task 结束任务。"
        else:
            outputs.append(ToolMessage(content=f"找不到工具: {tool_name}", tool_call_id=tool_call["id"]))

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
        # 🌟 定义高危工具
        DANGEROUS_TOOLS = ["run_shell", "mcp_install_plugin"]

        for tc in last_msg.tool_calls:
            if tc["name"] == "finish_task":
                return "end"
            # 如果命中高危工具，去审批节点
            if tc["name"] in DANGEROUS_TOOLS:
                return "need_approval"

        return "continue"

    return "end"


# ==========================================
# 4. 构建图
# ==========================================
workflow = StateGraph(AgentState)

workflow.add_node("manager", manager_node)
workflow.add_node("agent", agent_node)
workflow.add_node("tools", tools_node)
workflow.add_node("approval", approval_node)

workflow.add_edge(START, "manager")
workflow.add_edge("manager", "agent")


workflow.add_conditional_edges(
    "agent", should_continue,
    {
        "continue": "tools",
        "end": END,
        "need_approval": "approval"
    }
)
workflow.add_edge("approval", "tools")
workflow.add_edge("tools", "manager")


memory = MemorySaver()
# 编译图
app = workflow.compile(
    checkpointer=memory,
    interrupt_before=["approval"]
)