import json
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage, AIMessage
import os
import asyncio
import inspect

os.environ["OLLAMA_MAX_LOADED_MODELS"] = "1"

# 导入你自己的模块
from core.mcp_host import get_custom_tools,get_cold_tool,get_all_active_tools
from core.context_manager import context_mgr
from core.skill_router import skill_router


# ==========================================
# 1. 定义 State（全局黑板）
# ==========================================
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    final_messages: list  # 大管家打包好的上下文
    active_tools: list  # 当前挂载的工具
    steps: int  # 防死循环计数器
    task_plan: list[str]
    current_step: int


# ==========================================
# 3. 初始化大模型
# ==========================================
llm = ChatOllama(model="qwen3.5:9b",num_ctx=8192)


# ==========================================
# 4. 定义节点函数
# ==========================================
def manager_node(state: AgentState):
    print("\n[🧹 大管家] 正在打包上下文...")
    user_query = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_query = msg.content
            break
    if not user_query:
        user_query = "请根据之前的上下文继续执行。"

    cold_tools_hint=get_cold_tool()
    skills_prompt= skill_router.get_metadata_prompt()

    final_msgs = context_mgr.pack_context(
        messages=state["messages"],
        user_query=user_query,
        cold_tools_hint=cold_tools_hint,
        skills_prompt=skills_prompt
    )

    sys_instruction = """
【系统架构师指令】：
1. 如果你看到上方有技能列表，且用户的需求匹配，请先调用 `read_skill_sop`。
2. 如果你调用了 read_skill_sop，或者发现任务很复杂，**必须立刻调用 `create_task_plan` 工具**，将你要执行的步骤作为参数传进去。
3. 系统会根据你的 create_task_plan 自动追踪你的进度。
"""
    final_msgs[0].content += sys_instruction

    task_plan = state.get("task_plan", [])
    current = state.get("current_step", 0)
    if task_plan:
        # 防止越界，取当前任务和最大任务长度最小值
        safe_current = min(current, len(task_plan) - 1)
        plan_text = "\n".join([f"{i + 1}. {t}" for i, t in enumerate(task_plan)])
        task_prompt = f"""
【🎯 长期任务目标】：
{plan_text}
你当前正在执行第 {safe_current + 1} 步任务。请专注完成当前步骤，完成当前步骤后调用 finish_task。
"""
        final_msgs[0].content += task_prompt
        print(f"  -> [大管家] 已注入长期任务计划（当前进度: {safe_current + 1}/{len(task_plan)}）")

    #active_tools = get_all_active_tools(user_query)
    active_tools=get_custom_tools()

    return {
        "final_messages": final_msgs,
        "active_tools": active_tools,
        "steps": state.get("steps", 0) + 1,
    }


def update_plan_node(state: AgentState):
    print("\n[📝 规划更新] 模型主动上报了任务计划！")
    last_msg = state["messages"][-1]

    # 从 tool_call 里截获参数
    for tc in last_msg.tool_calls:
        if tc["name"] == "create_task_plan":
            steps = tc["args"].get("steps", [])
            print(f"  -> 计划已更新为: {steps}")

            # 必须伪造一条 ToolMessage，否则下次发给 LLM 会报错
            tool_msg = ToolMessage(
                content="系统已成功记录您的计划，现在开始执行第 1 步。",
                tool_call_id=tc["id"]
            )
            return {
                "task_plan": steps,
                "current_step": 0,
                "messages": [tool_msg]
            }
    return {}


def progress_node(state: AgentState):
    current = state.get("current_step", 0)
    task_plan = state.get("task_plan", [])

    # 如果已经走到最后一步了，就不再加了
    last_msg = state["messages"][-1]
    if not getattr(last_msg, "tool_calls", []):
        # 如果它啥也没干，强行注入一条警告，并让它重试
        warning_msg = SystemMessage(
            content="【🚨 系统中断】你还没有完成当前步骤！请立即调用必要的工具（如 write_file）来执行操作，禁止只输出空话！")
        return {"messages": [warning_msg], "current_step": current}  # 进度不变，重新思考

    print(f"\n📈 [系统] 任务进度推进：第 {current + 1} 步完成，准备进入第 {current + 2} 步。")
    return {"current_step": current + 1, "steps": 0}

def agent_node(state: AgentState):
    print("\n[🤖 主代理] 正在思考...")
    dynamic_llm = llm.bind_tools(state["active_tools"]) if state["active_tools"] else llm
    response = dynamic_llm.invoke(state["final_messages"])

    # 如果模型调用了工具，正常打印
    if getattr(response, "tool_calls", []):
        for tc in response.tool_calls:
            print(f"  -> 🎯 决定调用工具: {tc['name']}，参数: {tc['args']}")
            if tc["name"] == "finish_task":
                print(f"\n🏁 [大结局] 模型宣布任务结束：{tc['args'].get('summary')}")
    else:
        #  新增逻辑：如果模型没调工具，直接输出了文本，且当前有长期任务
        task_plan = state.get("task_plan", [])
        if task_plan and response.content:
            print(f"  -> 💬 模型给出了文本回答，但没调用 finish_task。系统自动封装。")
            # 我们强制给这个 response 注入一个 finish_task 的 tool_call，骗过系统
            response.tool_calls = [{
                "name": "finish_task",
                "args": {"summary": response.content},
                "id": "auto_finish_123"
            }]
        else:
            print(f"  -> 💬 决定直接回答。")

    return {"messages": [response]}


def tools_node(state: AgentState):
    print("\n[⚙️ 执行器] 正在执行工具...")
    last_msg = state["messages"][-1]
    outputs = []

    tool_map = {t.name: t for t in state["active_tools"]}
    executed_signatures = set()

    for tool_call in last_msg.tool_calls:
        tool_name = tool_call["name"]
        signature = f"{tool_name}_{json.dumps(tool_call['args'], sort_keys=True)}"
        if signature in executed_signatures:
            continue
        executed_signatures.add(signature)

        if tool_name in tool_map:
            tool = tool_map[tool_name]

            #先试着用同步跑，报错了再用异步跑
            try:
                print(f"  -> [同步工具] 正在调用 {tool_name}...")
                result = tool.invoke(tool_call["args"])
            except NotImplementedError:
                print(f"  -> [异步工具] 检测到官方异步工具，切换为异步执行 {tool_name}...")
                try:
                    # 在 Streamlit 的同步线程里强行拉起一个异步事件循环
                    result = asyncio.run(tool.ainvoke(tool_call["args"]))
                except Exception as e:
                    result = f"[异步执行失败] {e}"
            except Exception as e:
                result = f"[工具执行失败] {e}"
            outputs.append(ToolMessage(content=str(result), tool_call_id=tool_call["id"]))
            if "失败" in str(result) or "报错" in str(result) or "超时" in str(result):
                print(f"  -> ⚠️ 检测到工具失败，强制中止后续重试。")
                # 直接把警告塞进 ToolMessage，不要生成额外的 SystemMessage
                outputs[-1].content += "\n\n【⚠️ 系统强制指令】：该工具已执行失败或超时，请立刻停止重试！直接向用户报告失败原因，并调用 finish_task 结束任务。"
        else:
            outputs.append(ToolMessage(content=f"找不到工具: {tool_name}", tool_call_id=tool_call["id"]))

    # 强行在工具结果后面追加一条 System 催促消息
    task_plan = state.get("task_plan", [])
    current = state.get("current_step", 0)
    if task_plan and current < len(task_plan):
        next_step_hint = f"【系统提示】工具已执行完毕，你现在正在进行第 {current + 1} 步：{task_plan[current]}。请继续完成当前步骤，必须调用 finish_task 宣告结束。"
        outputs.append(SystemMessage(content=next_step_hint))

    return {"messages": outputs}


def should_continue(state: AgentState):
    last_msg = state["messages"][-1]
    task_plan = state.get("task_plan", [])
    current_step = state.get("current_step", 0)

    if state.get("steps", 0) > 10:
        return "end"

    if getattr(last_msg, "tool_calls", []):
        for tc in last_msg.tool_calls:
            if tc["name"] == "finish_task":
                if current_step + 1 < len(task_plan):
                    return "next_step"
                else:
                    return "end"
            if tc["name"] == "create_task_plan":
                return "update_plan"
        return "continue"
    # 如果模型没有调用工具，但有任务计划，强行推入下一步
    if task_plan and current_step + 1 < len(task_plan):
        return "next_step"

    return "end"

# ==========================================
# 5. 构建图
# ==========================================
workflow = StateGraph(AgentState)

workflow.add_node("manager", manager_node)
workflow.add_node("agent", agent_node)
workflow.add_node("tools", tools_node)
workflow.add_node("progress", progress_node)
workflow.add_node("update_plan", update_plan_node)

workflow.add_edge(START, "manager")
workflow.add_edge("manager", "agent")
#加边也加条件，且是三条边同时加。
workflow.add_conditional_edges(
    "agent", should_continue,
    {
        "continue": "tools",
        "end": END,
        "next_step": "progress",
        "update_plan": "update_plan"
    }
)
workflow.add_edge("progress", "manager")
workflow.add_edge("update_plan", "manager")
workflow.add_edge("tools", "manager")

# 编译图
app = workflow.compile()

# ==========================================
# 6. 本地测试
# ==========================================
if __name__ == "__main__":
    print("=== Agent OS 启动 ===")

    # 维护全局的会话状态
    chat_history = []
    current_plan = []
    current_step = 0
    planned = False

    while True:
        user_input = input("用户: ")
        chat_history.append(HumanMessage(content=user_input))

        inputs = {
            "messages": chat_history,
            "steps": 0,
            "task_plan": current_plan,  # 传入上一次的计划
            "current_step": current_step,  # 传入上一次的进度
        }

        print("\n--- 开始运行工作流 ---")
        try:
            # 拿到图运行完的最终状态
            final_state = None
            for event in app.stream(inputs, stream_mode="values"):
                final_state = event  # event 就是最新的 state 快照
                last_msg = event["messages"][-1]
                if hasattr(last_msg, "content") and last_msg.content:
                    if not isinstance(last_msg, HumanMessage):
                        print(f"\n🤖 输出: {last_msg.content}")

            # 关键：把图跑完的最新状态，保存回变量里，下一轮继续用！
            if final_state:
                chat_history = final_state["messages"]
                current_plan = final_state.get("task_plan", [])
                current_step = final_state.get("current_step", 0)

            print("\n--- 工作流执行完毕 ---")
        except Exception as e:
            print(f"\n❌ [系统崩溃] {e}")