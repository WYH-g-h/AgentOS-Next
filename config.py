import os
import sys

# 定位当前文件所在文件夹，并以该文件夹为坐标原点
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# 定义工作区
WORKSPACE_DIR = os.environ.get(
    "AGENT_WORKSPACE_DIR",
    os.path.join(BASE_DIR, "workspace")
)
WORKSPACE_DIR = os.path.abspath(WORKSPACE_DIR)
os.makedirs(WORKSPACE_DIR, exist_ok=True)

# 定义记忆文件夹
MEMORY_DIR=os.path.join(WORKSPACE_DIR,"memory")
# 分区定义
MEM_RESOURCES_DIR = os.path.join(MEMORY_DIR, "resources")   # 外部知识
MEM_USER_DIR = os.path.join(MEMORY_DIR, "user")             # 用户画像/偏好
MEM_DAILY_LOGS=os.path.join(MEMORY_DIR, "daily_logs")       # 历史日志
MEM_AGENT_DIR = os.path.join(MEMORY_DIR, "agent")           # agent 自身经验
MEM_AGENT_SKILLS = os.path.join(MEM_AGENT_DIR, "skills")    # agent 技能
MEM_AGENT_MEMS = os.path.join(MEM_AGENT_DIR, "memories")    # agent 事实
MEM_AGENT_LESSONS=os.path.join(MEM_AGENT_DIR,"lessons")     # agent 经验
MCP_REGISTRY_FILE = os.path.join(MEMORY_DIR, "mcp_registry.json")   # 外部mcp注册表
OUTPUTS_DIR = os.path.join(WORKSPACE_DIR, "outputs")        # 产出

# 工具运行时上限
TIME_LIMIT=30

# 子进程环境变量脱敏
SENSITIVE_KEYS = ["GITHUB_TOKEN", "WEATHER_API_KEY", "DEEPSEEK_API_KEY"]

# 兼容本地和云端
#IS_CLOUD = False
IS_CLOUD = os.environ.get("USE_CLOUD_MODEL", "true").lower() == "true"

# 用于测试路径是否正确的函数
def test():
    print("BASE_DIR:", BASE_DIR)

if __name__ == '__main__':
    test()