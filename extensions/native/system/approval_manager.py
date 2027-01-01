# extensions/native/system/approval_manager.py
"""
审批管理器（HITL 审批 + 记忆）：
- create_pending：记录待审批（写 RuntimeDB approvals 表）
- list_pending：待审批列表
- decide：用户决策（allow/deny + scope once/always/never_ask）
- is_decided(signature)：查该签名是否已有 always 决策（allowed/denied）
- remember：always/never_ask 时写持久化记忆（runtime_dir/approvals.json）

审批选项语义（decision + scope）：
  (allow, once)       同意本次
  (allow, always)     以后都同意
  (allow, never_ask)  不再询问（= always + 静默不弹）
  (deny, once)        拒绝本次
  (deny, always)      以后都拒绝
  (deny, never_ask)   不再询问（= always + 静默不弹）
"""
import json
import os

from core.definitions import keys
from core.logger import log
from core.registry import get


class ApprovalManager:
    def __init__(self):
        self._paths = None
        self._db = None

    def _ensure(self):
        if self._paths is None:
            self._paths = get(keys.PATHS)
        if self._db is None:
            from extensions.native.memory.runtime_db import RuntimeDB
            self._db = RuntimeDB(os.path.join(self._paths.runtime_dir, "state.db"))
        return self._db

    @property
    def _mem_file(self) -> str:
        self._ensure()
        return os.path.join(self._paths.runtime_dir, "approvals.json")

    def _load_memory(self) -> dict:
        try:
            p = self._mem_file
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    return json.load(f) or {}
        except Exception as e:
            log.debug(f"⚠️ [Approval] 读取 approvals.json 失败: {e}")
        return {}

    def _save_memory(self, data: dict):
        try:
            p = self._mem_file
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            log.warning(f"⚠️ [Approval] 写 approvals.json 失败: {e}")

    # ---- 待审批 ----

    def create_pending(self, session_id: str, tool: str, args: dict, signature: str, reason: str) -> int:
        db = self._ensure()
        return db.create_approval(session_id, tool, json.dumps(args, ensure_ascii=False), signature, reason)

    def list_pending(self) -> list:
        db = self._ensure()
        return db.list_approvals("pending")

    # ---- 决策 ----

    def decide(self, approval_id: int, decision: str, scope: str) -> bool:
        """decision: allow|deny；scope: once|always|never_ask。"""
        db = self._ensure()
        ok = db.decide_approval(approval_id, decision, scope)
        if ok and scope in ("always", "never_ask"):
            a = db.get_approval(approval_id)
            if a:
                self.remember(a["signature"], decision, scope)
        return ok

    # ---- 记忆 ----

    def remember(self, signature: str, decision: str, scope: str):
        """写持久化记忆（always/never_ask）。"""
        mem = self._load_memory()
        mem[signature] = {"decision": decision, "scope": scope}
        self._save_memory(mem)

    def is_decided(self, signature: str):
        """
        查该签名是否已有决策。
        返回 (decision, scope)：
          - ("allow", "always") / ("deny", "always") —— 持久记忆（approvals.json 或表 allowed/denied）
          - ("allow", "once")   / ("deny", "once")   —— 一次性（表 approved_once/denied_once，未消费）
          - (None, None) —— 未决
        once 的「消费」由调用方在工具执行后调 consume_once(signature) 完成。
        """
        # 1. always 记忆（approvals.json）
        mem = self._load_memory()
        if signature in mem:
            d = mem[signature]
            if d.get("decision") == "allow":
                return ("allow", d.get("scope", "always"))
            if d.get("decision") == "deny":
                return ("deny", d.get("scope", "always"))
        try:
            db = self._ensure()
            # 2. 表里 always 决策（allowed/denied）
            row = db.find_decision_by_signature(signature)
            if row:
                return (row.get("decision"), "always")
            # 3. 一次性决策（approved_once/denied_once，未消费）——不在这里消费
            once = db.find_once_decision(signature)
            if once:
                return (once.get("decision"), "once")
        except Exception:
            pass
        return (None, None)

    def consume_once(self, signature: str):
        """消费该签名的未消费 once 决策（工具执行后调用）。"""
        try:
            db = self._ensure()
            once = db.find_once_decision(signature)
            if once:
                db.consume_once(once["id"])
        except Exception as e:
            log.debug(f"⚠️ [Approval] consume_once 失败: {e}")
