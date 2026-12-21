# plugins/native_plugins/native_hookes.py
"""
原生核心钩子：
- native_sandbox: before_tool 沙箱拦截 + call_api 凭证注入
"""
import json
import urllib.parse

from core.registry import hook, get, Events
from core.logger import log
from core.definitions.sandbox import SandboxProtocol
from core.definitions.env_provider import EnvProviderProtocol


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