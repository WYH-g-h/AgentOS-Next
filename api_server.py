# api_server.py
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from sse_starlette.sse import EventSourceResponse
import json

from core.registry import get, scan_and_load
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
    async def event_generator():
        try:
            async for chunk in agent_engine.stream_trace(req.session_id, req.query):
                ev = chunk.get("event", "message")
                data = chunk.get("data", {})
                if ev == "text":
                    yield {"event": "message", "data": data.get("text", "")}
                elif ev == "meta":
                    yield {"event": "meta", "data": json.dumps(data, ensure_ascii=False)}
                else:
                    # tool_call / tool_result / text_done 都作为实时进度事件
                    yield {"event": ev, "data": json.dumps(data, ensure_ascii=False)}
            yield {"event": "end", "data": "done"}
        except Exception as e:
            yield {"event": "error", "data": str(e)}

    return EventSourceResponse(event_generator())




if __name__ == "__main__":
    uvicorn.run("api_server:app", host="127.0.0.1", port=8080, reload=False)