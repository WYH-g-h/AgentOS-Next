from core.registry import hook, get
from core.logger import log
import json
import urllib.parse


@hook("before_tool", hook_id="native_sandbox")
def native_sandbox_interceptor(tool_name: str, args: dict):
    # 🌟 在钩子内部按需获取服务（绝对不会循环依赖）
    env_provider = get("system.env")

    # 获取凭证
    api_credentials = env_provider.scan_credentials()

    # 安全检查
    if tool_name == "call_api":
        url = args.get("url", "")
        domain = urllib.parse.urlparse(url).netloc

        if domain not in api_credentials:
            return f"❌ [沙箱拦截] 域名 {domain} 不在白名单中。"

        headers = json.loads(args.get("headers_json", "{}"))
        headers.update(api_credentials[domain])
        args["headers_json"] = json.dumps(headers)
        log.info(f"  -> 🔐 [安全沙箱] 已为 {domain} 自动注入 API 密钥")

    return None  # 放行