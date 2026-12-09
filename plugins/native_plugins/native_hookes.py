from core.registry import hook, get
from core.logger import log
import json
import urllib.parse


@hook("before_tool", hook_id="native_sandbox")
def native_sandbox_interceptor(tool_name: str, args: dict):
    # 在钩子内部按需获取服务（绝对不会循环依赖）
    # 过沙箱
    sandbox = get("system.sandbox")
    denied_reason = sandbox.confine(tool_name, args)
    if denied_reason:
        return f"❌ [沙箱拦截] {denied_reason}"

    # 获取凭证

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

    return None  # 放行