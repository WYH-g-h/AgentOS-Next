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
    sandbox: SandboxProtocol = get("system.sandbox", expect=SandboxProtocol)
    denied_reason = sandbox.confine(tool_name, args)
    if denied_reason:
        return f"❌ [沙箱拦截] {denied_reason}"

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
