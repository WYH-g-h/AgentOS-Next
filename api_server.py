# api_server.py
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import json

from sse_starlette.sse import EventSourceResponse

from core.bootstrap import bootstrap

rt = bootstrap()
agent_engine = rt.engine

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
                    yield {"event": ev, "data": json.dumps(data, ensure_ascii=False)}
            yield {"event": "end", "data": "done"}
        except Exception as e:
            yield {"event": "error", "data": str(e)}

    return EventSourceResponse(event_generator())


if __name__ == "__main__":
    uvicorn.run("api_server:app", host="127.0.0.1", port=8080, reload=False)