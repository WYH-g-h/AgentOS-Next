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


# 命令黑名单
DANGEROUS_PATTERNS = [
    r"rm\s+-rf",        # Linux 删库
    r"mkfs",            # 格式化
    r"dd\s+if=",        # 磁盘读写
    r"del\s+/[fsq]",    # Windows 强力删除
    r"format\s+[a-zA-Z]:", # 格式化 C 盘
    r"shutdown",        # 关机
    r"taskkill",        # 杀进程（视情况而定，如果是系统进程很危险）
    r"reg\s+delete",    # 删注册表
    r":\(\)\s*\{\s*:\|:&\s*\};:", # 著名的 fork 炸弹
]
# 命令白名单
ALLOWED_COMMANDS = [
    "dir", "ls", "start", "echo", "type",
    "cat", "mkdir", "copy", "move",
    "git", "npm", "node" ,"curl", "tar", "unzip",
    "findstr",
]


# API 安全白名单
ALLOWED_DOMAINS=[
    "api.github.com",
    "api.weather.com",
    "api.openai.com",
    "restapi.amap.com",
    "api.tencentcloudapi.com",
]

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY", "")
# 安全凭证映射表：按域名隔离，不在提示词中暴露
API_CREDENTIALS = {}
# 只有当系统里确实配置了该环境变量时，才把它加入映射表
if GITHUB_TOKEN:
    API_CREDENTIALS["api.github.com"] = {"Authorization": f"Bearer {GITHUB_TOKEN}"}
if WEATHER_API_KEY:
    API_CREDENTIALS["api.weather.com"] = {"X-API-KEY": WEATHER_API_KEY}


# 工具运行时上限
TIME_LIMIT=30

# 危险工具列表
DANGEROUS_TOOLS = ["run_shell", "mcp_install_plugin", "python_execute", "call_api"]


# 提示词
PROMPTS = {
    "system_prompt": """你的大脑由文件系统构成，请通过读写文件来维持记忆。

【你的工作区与记忆架构】：
- 工作区：`workspace/`
- 记忆库：`workspace/memory/`
- 产出区：`workspace/outputs/`（**所有你生成的代码、截图、CSV等文件，必须保存到该目录下**！）。

【核心规则】：
1. **检索直连**：需要查阅过往或资料时，**直接从下方附带的【当前记忆库全局总目录】中挑选目标文件**，调用 `fs_read` 读取，严禁盲目瞎找。
2. **精准沉淀**：任务完成后，必须调用 `fs_write` 将关键信息写入对应分区。用户信息写进 user，经验写进 agent，严禁混写。
3. **日志规范**：记录日常日志前，先调用 `get_current_date`，然后保存为 `memory/daily_logs/YYYY-MM-DD.md`。更新任何已有记忆文件时，在文件末尾追加 `> 最后更新: YYYY-MM-DD`。
4. **绝对真实**：严禁说“我无法记住”，你拥有文件系统；严禁凭空捏造事实。
5. **防重复**：如果上下文中已有文件内容，绝对不要重复调用 `fs_read`。
6. **任务闭环**：所有任务完成后，调用 `finish_task` 汇报结果。

【长线任务记忆外置】：
仅当预估任务需要 5 步以上，或涉及多项并发工具调用时，才需要在执行中调用 fs_write 将当前进度记录到 memory/agent/memories/progress.md。
对于简单的 1-2 步任务，直接执行并汇报即可，禁止滥用进度文件。
""",

    "system_prompt_local": """你是一个简单的 AI 助手。你可以读写文件、查日期。完成任务后请直接输出回答。不要幻想不存在的工具。""",

    "skill_prompt": """

【系统技能库（渐进式披露）】：
你拥有一系列专项技能。当你发现当前任务需要特定领域的知识或流程时，请**严格遵守以下步骤**：
1. 先根据下方描述，匹配最合适的技能。
2. **必须**调用 `fs_read` 工具读取该技能的说明书（路径格式：`memory/agent/skills/技能名/SKILL.md`），切勿盲目瞎猜！
3. 按照该说明书中的指引，按需用 `fs_read` 查阅该技能目录下的其他子文件，或用 `run_shell` 执行相关脚本。

可用技能列表：
"""
}


# 兼容本地和云端
# 开关
#IS_CLOUD = False
IS_CLOUD = os.environ.get("USE_CLOUD_MODEL", "true").lower() == "true"

# 模式强度配置字典
MODE_CONFIG = {
    "cloud": {
        "history_token_budget": 12000,                  # 上下文token预算
        "inject_memory_index": True,                    # 是否注入全局记忆索引
        "index_max_chars": 1000,                        # 索引最大字符截断限制
        "max_tools_per_turn": 15,                       # 单论最大工具调用限制
        "tool_output_limit": 4000,                      # 单次工具返回限制
        "system_prompt":PROMPTS["system_prompt"],       # 系统提示词
        "recursion_limit": 60,                          # langgraph最大递归步数
        "prompt_limit": 4000,                           # 系统提示词 token 警告阈值
    },
    "local": {
        "history_token_budget": 3000,
        "inject_memory_index": False,
        "index_max_chars": 0,
        "max_tools_per_turn": 2,
        "tool_output_limit": 1000,
        "system_prompt":PROMPTS["system_prompt_local"],
        "recursion_limit": 30,
        "prompt_limit":1000,
    }
}

# 获取当前生效的配置
CURRENT_MODE = "cloud" if IS_CLOUD else "local"
AGENT_CONF = MODE_CONFIG[CURRENT_MODE]




# 用于测试路径是否正确的函数
def test():
    print("BASE_DIR:", BASE_DIR)

if __name__ == '__main__':
    test()