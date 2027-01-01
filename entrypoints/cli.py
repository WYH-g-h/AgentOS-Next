# entrypoints/cli.py
"""
命令行入口：不依赖 Streamlit，纯后端运行。
用法：
  python entrypoints/cli.py                      # 交互式 REPL
  python entrypoints/cli.py "你好"               # 一次性对话
  python entrypoints/cli.py --session <id> "..." # 指定会话
"""
import os
import sys

# 把项目根加入 sys.path（python entrypoints/cli.py 时 sys.path[0] 是 entrypoints/）
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import argparse
import asyncio
import atexit

from core import events as ev
from core.bootstrap import bootstrap
from entrypoints.packages import ALL as PACKAGES

_loop = asyncio.new_event_loop()
asyncio.set_event_loop(_loop)
atexit.register(_loop.close)

_APPROVAL_OPTIONS = [
    ("allow", "once", "同意本次"),
    ("allow", "always", "以后都同意"),
    ("allow", "never_ask", "不再询问（同意）"),
    ("deny", "once", "拒绝本次"),
    ("deny", "always", "以后都拒绝"),
    ("deny", "never_ask", "不再询问（拒绝）"),
]

def _run_once(engine, session_id: str, query: str | None = None, resume: dict | None = None):
    """
    跑一次 stream_trace。遇到 approval_required → 交互审批 → resume 继续。
    """
    async def _go():
        nonlocal resume
        while True:
            pending_items = []
            async for chunk in engine.stream_trace(session_id, query, resume=resume):
                e = chunk.get("event")
                data = chunk.get("data", {})
                if e == ev.TOOL_CALL:
                    print(f"  🎯 {data.get('name')} {data.get('args')}", flush=True)
                elif e == ev.TOOL_RESULT:
                    print(f"  ⚙️ {(data.get('preview') or '')[:120]}", flush=True)
                elif e == ev.TEXT:
                    print(data.get("text", ""), flush=True)
                    print(flush=True)
                elif e == ev.APPROVAL_REQUIRED:
                    payload = data if isinstance(data, dict) else {}
                    pending_items.extend(payload.get("items", []))
            if not pending_items:
                return
            from extensions.native.system.approval_manager import ApprovalManager
            am = ApprovalManager()
            last_aid = None
            for item in pending_items:
                aid = item.get("approval_id")
                tool = item.get("tool", "")
                args = item.get("args", {})
                reason = item.get("reason", "")
                print(f"\n⏳ 需要审批 #{aid}: {tool}", flush=True)
                print(f"   参数: {args}", flush=True)
                print(f"   原因: {reason}", flush=True)
                for i, (_, _, label) in enumerate(_APPROVAL_OPTIONS, 1):
                    print(f"   {i}) {label}", flush=True)
                try:
                    choice = input("请选择（1-6）> ").strip()
                except (EOFError, KeyboardInterrupt):
                    return
                try:
                    idx = int(choice) - 1
                    decision, scope, _ = _APPROVAL_OPTIONS[idx]
                except Exception:
                    print("无效选择，默认拒绝本次。", flush=True)
                    decision, scope = "deny", "once"
                am.decide(aid, decision, scope)
                last_aid = aid
            # resume 继续（用最后一个审批的 id）
            resume = {"approval_id": last_aid}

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
        _run_once(engine, session_id, query=args.query)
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
