import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from sse_starlette.sse import EventSourceResponse
import json

# 1. 启动微内核
from core.registry import get, scan_and_load
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from core.engine import AgentEngine

# 初始化微内核
scan_and_load("plugins")
workspace = get("system.workspace")
workspace.init_environment()

# 实例化引擎
agent_engine = AgentEngine()

# 2. 初始化 FastAPI 应用
app = FastAPI(title="AgentOS API", description="微内核 Agent 后端接口")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# 3. 定义请求和响应的 Pydantic 模型
# ==========================================
class ChatRequest(BaseModel):
    session_id: str
    query: str


class ResumeRequest(BaseModel):
    session_id: str
    action: str
    tool_call_id: Optional[str] = None


class ChatResponse(BaseModel):
    status: str
    response: str


# ==========================================
# 4. 编写路由接口
# ==========================================

# 普通对话接口
@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    try:
        res = await agent_engine._run_graph(
            agent_engine.get_config(req.session_id),
            {"messages": [HumanMessage(content=req.query)], "steps": 0}
        )

        # 🌟 核心修复：如果触发了审批，要明确告诉客户端（或者你可以在这里写自动拒绝逻辑）
        if res["status"] == "interrupted":
            return ChatResponse(
                status="interrupted",
                response=f"⚠️ 高危操作已拦截，等待审批。触发工具：{res.get('pending_tools', '未知')}"
            )

        return ChatResponse(status=res["status"], response=res["response"])
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# 流式对话接口（SSE）
@app.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    async def event_generator():
        try:
            config = agent_engine.get_config(req.session_id)
            inputs = {"messages": [HumanMessage(content=req.query)], "steps": 0}

            yield {"event": "start", "data": "开始思考"}

            async for event in agent_engine.graph.astream(inputs, stream_mode="values", config=config):
                if "messages" in event and event["messages"]:
                    last = event["messages"][-1]
                    if isinstance(last, AIMessage) and last.content:
                        yield {"event": "message", "data": last.content}
                    elif isinstance(last, AIMessage) and getattr(last, "tool_calls", None):
                        yield {"event": "tool_call", "data": json.dumps([tc["name"] for tc in last.tool_calls])}

            yield {"event": "end", "data": "done"}

        except Exception as e:
            yield {"event": "error", "data": str(e)}

    return EventSourceResponse(event_generator())


#  审批接口
@app.post("/resume")
async def resume(req: ResumeRequest):
    try:
        if req.action == "reject":
            # 如果 API 没传 tool_call_id，尝试自动从当前状态里找一下
            if not req.tool_call_id:
                state = agent_engine.graph.get_state(agent_engine.get_config(req.session_id))
                if state.values.get("messages"):
                    last_msg = state.values["messages"][-1]
                    if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
                        req.tool_call_id = last_msg.tool_calls[0]["id"]

            if not req.tool_call_id:
                raise HTTPException(status_code=400, detail="缺少 tool_call_id，无法拒绝。")

            # 构造拒绝消息
            reject_msg = ToolMessage(
                content="❌ 人类拒绝了该高危操作。",
                tool_call_id=req.tool_call_id
            )

            #  直接调用引擎的 reject 方法
            async for res in agent_engine.reject(req.session_id, [reject_msg]):
                return {"status": res["status"], "response": res["response"]}

        else:
            #  直接调用引擎的 resume 方法
            async for res in agent_engine.resume(req.session_id):
                return {"status": res["status"], "response": res["response"]}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==========================================
# 5. 启动入口
# ==========================================
if __name__ == "__main__":
    #reload:改代码后自动重启
    uvicorn.run("api_server:app", host="127.0.0.1", port=8080, reload=False)