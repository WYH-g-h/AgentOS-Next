import os
from core.definitions.env_provider import EnvProviderProtocol

class EnvProvider(EnvProviderProtocol):
    """环境变量提供者，屏蔽底层是读系统变量还是读云端配置"""

    def get_secret(self, key: str, default: str = "") -> str:
        # 这里可以加解密逻辑、或者换成读 Vault/数据库
        return os.environ.get(key, default)

    def scan_credentials(self) -> dict:
        """
        扫描所有相关凭证，返回 {域名: {Header Key: Header Value}} 格式的映射表
        这个通常只在系统启动时调用一次
        """
        creds = {}
        github_token = self.get_secret("GITHUB_TOKEN")
        if github_token:
            creds["api.github.com"] = {"Authorization": f"Bearer {github_token}"}

        weather_key = self.get_secret("WEATHER_API_KEY")
        if weather_key:
            creds["api.weather.com"] = {"X-API-KEY": weather_key}

        return creds