# api_server.py
from contextlib import asynccontextmanager
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from sse_starlette.sse import EventSourceResponse

from core.bootstrap import bootstrap
from core import events as ev

_rt = None
agent_engine = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _rt, agent_engine
    _rt = bootstrap()
    agent_engine = _rt.engine
    yield


app = FastAPI(
    title="AgentOS API",
    description="微内核 Agent 后端接口",
    lifespan=lifespan,
)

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
                yield ev.format_sse(chunk)
            yield ev.format_sse({"event": ev.END, "data": {}})
        except Exception as e:
            yield ev.format_sse({"event": ev.ERROR, "data": str(e)})

    return EventSourceResponse(event_generator())


if __name__ == "__main__":
    uvicorn.run("api_server:app", host="127.0.0.1", port=8080, reload=False)