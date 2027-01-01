# extensions/native/hooks.py
"""
原生核心钩子：
- native_sandbox: before_tool 沙箱拦截 + 审批（查记忆/需审批标记）+ call_api 凭证注入
- approval_consume_once: after_tool 消费 once（allow once 执行后 / deny once 拦截后）
- context_compressor: before_llm 上下文压缩
"""
import json
import urllib.parse

from core.definitions.env_provider import EnvProviderProtocol
from core.definitions.sandbox import SandboxProtocol
from core.logger import log
from core.registry import Events, get, hook


def _sig_of(tool_name: str, args: dict) -> str | None:
    """资源级指纹：优先 ToolProvider.repeat_signature，缺失全参数 md5。"""
    try:
        from core.definitions import keys
        tp = get(keys.TOOL_PROVIDER)
        fn = getattr(tp, "repeat_signature", None)
        if callable(fn):
            return fn(tool_name, args)
    except Exception:
        pass
    try:
        import hashlib
        import json as _json
        s = _json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
        return f"{tool_name}::{hashlib.md5(s.encode('utf-8')).hexdigest()[:12]}"
    except Exception:
        return f"{tool_name}::{str(args)[:80]}"


@hook(Events.BEFORE_TOOL, hook_id="native_sandbox")
def native_sandbox_interceptor(tool_name: str, args: dict):
    sandbox = get("system.sandbox", expect=SandboxProtocol)
    denied_reason = sandbox.confine(tool_name, args)
    if denied_reason:
        # 需审批：查记忆（always/once）→ 放行/拒绝/未决创建 pending + NEEDS_APPROVAL 标记
        try:
            from extensions.native.system.approval_manager import ApprovalManager
            sig = _sig_of(tool_name, args)
            am = ApprovalManager()
            decision, scope = am.is_decided(sig)
            if decision == "allow":
                pass  # allow（always 或 once）→ 放行；once 的消费在 AFTER_TOOL
            elif decision == "deny":
                return f"❌ [审批拒绝] {denied_reason}"
            else:
                approval_id = am.create_pending("", tool_name, args, sig, denied_reason)
                return f"⏳ [NEEDS_APPROVAL id={approval_id}] {tool_name}: {denied_reason}"
        except Exception as e:
            log.warning(f"  -> ⚠️ [审批] 处理失败，回退直接拒绝: {e}")
            return f"❌ [沙箱拦截] {denied_reason}"

    # 凭证注入（原逻辑）
    if tool_name == "call_api":
        env_provider: EnvProviderProtocol = get("system.env", expect=EnvProviderProtocol)
        api_credentials = env_provider.scan_credentials()

        parsed = urllib.parse.urlparse(args.get("url", ""))
        domain = (parsed.hostname or "").lower()

        if domain in api_credentials:
            headers = json.loads(args.get("headers_json", "{}"))
            headers.update(api_credentials[domain])
            args["headers_json"] = json.dumps(headers)
            log.info(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")

    return None


@hook(Events.AFTER_TOOL, hook_id="approval_consume_once")
def approval_consume_once_after_tool(tool_name: str, args: dict, result: str = "", **kwargs):
    """
    工具执行后 / 钩子拦截后消费 once（幂等：always 时 find_once_decision 为空，什么都不做）。
    allow once → 工具执行后消费；deny once → 拦截后（graph 补发 AFTER_TOOL）消费。
    """
    try:
        from extensions.native.system.approval_manager import ApprovalManager
        sig = _sig_of(tool_name, args)
        if sig:
            ApprovalManager().consume_once(sig)
    except Exception:
        pass
    return None


@hook(Events.BEFORE_LLM, hook_id="context_compressor")
async def context_compress_hook(state: dict, **kwargs):
    def _text_of_any(content) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return " ".join(
                b.get("text", "") for b in content
                if isinstance(b, dict) and b.get("type") == "text"
            )
        return str(content or "")
    try:
        compressor = get("context.compressor")
        messages = state.get("messages", [])
        if not messages:
            return None
        query = ""
        for m in reversed(messages):
            if m.__class__.__name__ == "HumanMessage":
                c = getattr(m, "content", "")
                query = c if isinstance(c, str) else _text_of_any(c)
                break
        if hasattr(compressor, "compress_async"):
            new_messages = await compressor.compress_async(messages, query=query)
        else:
            new_messages = compressor.compress(messages, query=query)
        if new_messages is not messages:
            state["messages"] = new_messages
    except Exception as e:
        log.warning(f"  -> ⚠️ [压缩钩子] 执行失败，跳过: {e}")
    return None
