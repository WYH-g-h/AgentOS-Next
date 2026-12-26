# entrypoints/api_server.py
import sys
import os

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from contextlib import asynccontextmanager
from typing import Optional
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from sse_starlette.sse import EventSourceResponse

from core.bootstrap import bootstrap
from core import events as ev
from core.registry import get
from langchain_core.messages import HumanMessage

PACKAGES = (
    "extensions.native",
    "extensions.toolchain",
    "extensions.tools_native",
    "extensions.external_plugins",
)

_rt = None
agent_engine = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _rt, agent_engine
    _rt = bootstrap(packages=PACKAGES)
    agent_engine = _rt.engine
    yield


app = FastAPI(title="AgentOS API", description="微内核 Agent 后端接口", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Pydantic 模型 ----------

class ChatRequest(BaseModel):
    session_id: str
    query: str


class ChatResponse(BaseModel):
    status: str
    response: str


class CreateSessionRequest(BaseModel):
    name: Optional[str] = "新对话"


class RenameSessionRequest(BaseModel):
    name: str


class ProfileSwitchRequest(BaseModel):
    profile_id: str


# ---------- 健康 / 模型 / Profile / 工具 ----------

@app.get("/health")
async def health():
    try:
        prof = get("system.profile").current()
        tp = get("tool.provider")
        tools = tp.get_tools_cached()
        return {"status": "ok", "profile": prof.get("id"), "tools_count": len(tools)}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


@app.get("/models")
async def list_models():
    from extensions.native.system.llm_models import MODELS
    try:
        provider = get("llm.provider")
        current_name = provider.current_name() if hasattr(provider, "current_name") else None
    except Exception:
        current_name = None
    items = []
    for name, cfg in MODELS.items():
        items.append({
            "name": name,
            "provider": cfg.get("provider"),
            "model": cfg.get("model"),
            "context_window": cfg.get("context_window") or cfg.get("num_ctx"),
            "current": name == current_name,
        })
    return {"current": current_name, "models": items}


@app.get("/profiles")
async def list_profiles():
    prof = get("system.profile")
    return {"current": prof.current_id(), "profiles": prof.list()}


@app.post("/profiles/switch")
async def switch_profile(req: ProfileSwitchRequest):
    ok = get("system.profile").switch(req.profile_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"未知 profile: {req.profile_id}")
    return {"status": "ok", "current": get("system.profile").current_id()}


@app.get("/tools")
async def list_tools():
    tp = get("tool.provider")
    tools = await tp.get_tools()
    items = [{"name": getattr(t, "name", ""), "description": (getattr(t, "description", "") or "")[:200]} for t in tools]
    return {"count": len(items), "tools": items}


# ---------- 会话管理 ----------

@app.get("/sessions")
async def list_sessions():
    return {"sessions": get("memory.store").list_sessions()}


@app.post("/sessions")
async def create_session(req: CreateSessionRequest):
    sid = get("memory.store").create_session(req.name or "新对话")
    return {"session_id": sid}


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    get("memory.store").delete_session(session_id)
    return {"status": "ok"}


@app.patch("/sessions/{session_id}")
async def rename_session(session_id: str, req: RenameSessionRequest):
    get("memory.store").rename_session(session_id, req.name)
    return {"status": "ok"}


@app.get("/sessions/{session_id}/messages")
async def get_session_messages(session_id: str):
    msgs = get("memory.store").load_session_history(session_id)
    out = []
    for m in msgs:
        role = "user" if isinstance(m, HumanMessage) else "assistant"
        out.append({"role": role, "content": getattr(m, "content", "")})
    return {"session_id": session_id, "messages": out}


@app.get("/sessions/{session_id}/traces")
async def get_session_traces(session_id: str):
    return {"session_id": session_id, "traces": get("memory.store").load_traces(session_id)}


# ---------- 对话 ----------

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
    uvicorn.run("entrypoints.api_server:app", host="127.0.0.1", port=8080, reload=False)