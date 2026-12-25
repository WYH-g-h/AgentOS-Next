# entrypoints/cli.py
"""
命令行入口：不依赖 Streamlit，纯后端运行。
用法：
  python entrypoints/cli.py                      # 交互式 REPL
  python entrypoints/cli.py "你好"               # 一次性对话
  python entrypoints/cli.py --session <id> "..." # 指定会话
"""
import sys
import os

# 把项目根加入 sys.path（python entrypoints/cli.py 时 sys.path[0] 是 entrypoints/）
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import asyncio
import argparse
import atexit

from core.bootstrap import bootstrap
from core import events as ev

PACKAGES = (
    "extensions.native",
    "extensions.toolchain",
    "extensions.tools_native",
    "extensions.external_plugins",
)

_loop = asyncio.new_event_loop()
asyncio.set_event_loop(_loop)
atexit.register(_loop.close)


def _run_once(engine, session_id: str, query: str):
    async def _go():
        async for chunk in engine.stream_trace(session_id, query):
            e = chunk.get("event")
            data = chunk.get("data", {})
            if e == ev.TOOL_CALL:
                print(f"  🎯 {data.get('name')} {data.get('args')}", flush=True)
            elif e == ev.TOOL_RESULT:
                print(f"  ⚙️ {(data.get('preview') or '')[:120]}", flush=True)
            elif e == ev.TEXT:
                print(data.get("text", ""), flush=True)
                print(flush=True)
    _loop.run_until_complete(_go())


def main():
    parser = argparse.ArgumentParser(description="AgentOS CLI")
    parser.add_argument("query", nargs="?", default=None, help="一次性对话内容")
    parser.add_argument("--session", default=None, help="指定 session_id（不传则新建）")
    args = parser.parse_args()

    rt = bootstrap(packages=PACKAGES)
    engine = rt.engine
    memory_mgr = rt.memory_store

    if args.query:
        session_id = args.session or memory_mgr.create_session()
        _run_once(engine, session_id, args.query)
        return

    session_id = args.session
    label = session_id or "新会话（首次提问时创建）"
    print(f"AgentOS CLI（session={label}）。输入 exit 退出。")
    while True:
        try:
            q = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            continue
        if q.lower() in ("exit", "quit"):
            break
        if not session_id:
            session_id = memory_mgr.create_session()
            print(f"（已创建会话: {session_id}）")
        _run_once(engine, session_id, q)


if __name__ == "__main__":
    main()