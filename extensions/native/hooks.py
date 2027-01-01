# extensions/native/hooks.py
"""
原生核心钩子：
- native_sandbox: before_tool 沙箱拦截 + call_api 凭证注入
"""
import json
import urllib.parse

from core.definitions.env_provider import EnvProviderProtocol
from core.definitions.sandbox import SandboxProtocol
from core.logger import log
from core.registry import Events, get, hook


@hook(Events.BEFORE_TOOL, hook_id="native_sandbox")
def native_sandbox_interceptor(tool_name: str, args: dict):
    def _make_signature(tool_name: str, args: dict) -> str:
        """资源级指纹：优先 ToolProvider.repeat_signature，缺失用全参数 md5。"""
        try:
            from core.definitions import keys
            from core.registry import get as _get
            tp = _get(keys.TOOL_PROVIDER)
            sig = getattr(tp, "repeat_signature", None)
            if callable(sig):
                return sig(tool_name, args)
        except Exception:
            pass
        try:
            import hashlib
            import json as _json
            s = _json.dumps(args, ensure_ascii=False, sort_keys=True)
            return f"{tool_name}::{hashlib.md5(s.encode('utf-8')).hexdigest()[:12]}"
        except Exception:
            return f"{tool_name}::{str(args)[:80]}"
    sandbox = get("system.sandbox", expect=SandboxProtocol)
    denied_reason = sandbox.confine(tool_name, args)
    if denied_reason:
        # 需审批：查记忆（always allow/deny）→ 未决则创建 pending + 返回 NEEDS_APPROVAL 标记
        try:
            from extensions.native.system.approval_manager import ApprovalManager

            sig = _make_signature(tool_name, args)
            am = ApprovalManager()
            decided = am.is_decided(sig)
            if decided == "allow":
                pass  # 已 always allow → 放行（继续走凭证注入）
            elif decided == "deny":
                return f"❌ [审批拒绝] {denied_reason}"
            else:
                # 未决 → 创建 pending + 返回 NEEDS_APPROVAL 标记
                am.create_pending("", tool_name, args, sig, denied_reason)
                return f"⏳ [NEEDS_APPROVAL] {tool_name}: {denied_reason}"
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
