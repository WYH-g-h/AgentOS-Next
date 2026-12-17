# plugins/native_plugins/native_hookes.py
from core.registry import hook, get, Events
from core.logger import log
import json
import urllib.parse

from core.native.approval_policy import approval_rule
from core.native.config import DANGEROUS_TOOLS


@hook(Events.BEFORE_TOOL, hook_id="native_sandbox")
def native_sandbox_interceptor(tool_name: str, args: dict):
    sandbox = get("system.sandbox")
    denied_reason = sandbox.confine(tool_name, args)
    if denied_reason:
        return f"❌ [沙箱拦截] {denied_reason}"

    if tool_name == "call_api":
        env_provider = get("system.env")
        api_credentials = env_provider.scan_credentials()

        parsed = urllib.parse.urlparse(args.get("url", ""))
        domain = parsed.netloc

        if domain in api_credentials:
            headers = json.loads(args.get("headers_json", "{}"))
            headers.update(api_credentials[domain])
            args["headers_json"] = json.dumps(headers)
            log.info(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")

    return None


@approval_rule(priority=10)
def dangerous_tool_rule(state):
    """内置规则：本轮 tool_calls 里命中 DANGEROUS_TOOLS 即需审批。"""
    messages = state.get("messages", [])
    if not messages:
        return None
    last = messages[-1]
    tcs = getattr(last, "tool_calls", None) or []
    hit = [tc["name"] for tc in tcs if tc["name"] in DANGEROUS_TOOLS]
    if hit:
        return f"调用了危险工具: {', '.join(hit)}"
    return None


# ==========================================
# 审批生命周期示例 hook（通知型，collect=True）
# ==========================================

@hook(Events.ON_APPROVAL_REQUIRED, hook_id="audit_log_required", collect=True)
def _audit_approval_required(state, pending):
    log.warning(f"⏸️ [审批审计] 触发审批，待审工具: {pending['pending_tools']}")
    # 可在此推送 Webhook / 写审计日志
    return None


@hook(Events.ON_APPROVAL_APPROVED, hook_id="audit_log_approved", collect=True)
def _audit_approval_approved(pending):
    log.info(f"✅ [审批审计] 人类已批准: {[t['name'] for t in pending['pending_tools']]}")
    return None


@hook(Events.ON_APPROVAL_REJECTED, hook_id="audit_log_rejected", collect=True)
def _audit_approval_rejected(pending):
    log.info(f"❌ [审批审计] 人类已拒绝: {[t['name'] for t in pending['pending_tools']]}")
    return None