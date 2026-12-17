# api_server.py
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from sse_starlette.sse import EventSourceResponse
import json

from core.registry import get, scan_and_load
from langchain_core.messages import ToolMessage
from core.engine import AgentEngine

scan_and_load("plugins")
workspace = get("system.workspace")
workspace.init_environment()

agent_engine = AgentEngine()

app = FastAPI(title="AgentOS API", description="微内核 Agent 后端接口")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    try:
        res = await agent_engine.chat(req.session_id, req.query)
        if res["status"] == "interrupted":
            return ChatResponse(
                status="interrupted",
                response=f"⚠️ 高危操作已拦截，等待审批。触发工具：{res.get('pending_tools', '未知')}"
            )
        return ChatResponse(status=res["status"], response=res["response"])
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    """SSE：直接复用 Engine 的 stream_trace，记忆保存、审批事件、错误兜底全部一致。"""
    async def event_generator():
        try:
            async for chunk in agent_engine.stream_trace(req.session_id, req.query):
                if "meta" in chunk:
                    yield {"event": "meta", "data": json.dumps(chunk["meta"], ensure_ascii=False)}
                elif "text" in chunk:
                    yield {"event": "message", "data": chunk["text"]}
            yield {"event": "end", "data": "done"}
        except Exception as e:
            yield {"event": "error", "data": str(e)}

    return EventSourceResponse(event_generator())


@app.post("/resume")
async def resume(req: ResumeRequest):
    try:
        if req.action == "reject":
            # Engine 内部会遍历全部 tool_call_ids 构造拒绝消息
            reject_msgs = None
            if req.tool_call_id:
                reject_msgs = [ToolMessage(
                    content="❌ 人类拒绝了该高危操作。",
                    tool_call_id=req.tool_call_id
                )]
            res = await agent_engine.reject(req.session_id, reject_msgs)
        else:
            res = await agent_engine.resume(req.session_id)

        return {"status": res["status"], "response": res["response"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run("api_server:app", host="127.0.0.1", port=8080, reload=False)