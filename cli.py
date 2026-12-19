# cli.py
"""
命令行入口：不依赖 Streamlit，纯后端运行。
用法：
  python cli.py                      # 交互式 REPL
  python cli.py "你好"               # 一次性对话
  python cli.py --session <id> "..." # 指定会话
"""
import sys
import asyncio
import argparse

from core.bootstrap import bootstrap


def _run_once(engine, session_id: str, query: str):
    async def _go():
        async for chunk in engine.stream_trace(session_id, query):
            ev = chunk.get("event")
            data = chunk.get("data", {})
            if ev == "tool_call":
                print(f"  🎯 {data.get('name')} {data.get('args')}", flush=True)
            elif ev == "tool_result":
                print(f"  ⚙️ {data.get('preview', '')[:120]}", flush=True)
            elif ev == "text":
                print(data.get("text", ""), flush=True)
    asyncio.run(_go())


def main():
    parser = argparse.ArgumentParser(description="AgentOS CLI")
    parser.add_argument("query", nargs="?", default=None, help="一次性对话内容")
    parser.add_argument("--session", default=None, help="指定 session_id（不传则新建）")
    args = parser.parse_args()

    rt = bootstrap()
    engine = rt.engine
    memory_mgr = rt.memory_store

    if args.query:
        session_id = args.session or memory_mgr.create_session()
        _run_once(engine, session_id, args.query)
        return

    # 交互式 REPL
    session_id = args.session or memory_mgr.create_session()
    print(f"AgentOS CLI（session={session_id}）。输入 exit 退出。")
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
        _run_once(engine, session_id, q)


if __name__ == "__main__":
    main()