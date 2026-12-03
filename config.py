import os
import sys

# 定位当前文件所在文件夹，并以该文件夹为坐标原点
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

CORE_DIR=os.path.join(BASE_DIR,'core')

WORKSPACE_DIR = os.path.join(BASE_DIR, "workspace")
MEMORY_DIR=os.path.join(WORKSPACE_DIR,"memory")

# 🌟 分区定义
MEM_RESOURCES_DIR = os.path.join(MEMORY_DIR, "resources")   # 外部知识
MEM_USER_DIR = os.path.join(MEMORY_DIR, "user")             # 用户画像/偏好

MEM_DAILY_LOGS=os.path.join(MEMORY_DIR, "daily_logs")       # 历史日志


MEM_AGENT_DIR = os.path.join(MEMORY_DIR, "agent")           # agent 自身经验
MEM_AGENT_SKILLS = os.path.join(MEM_AGENT_DIR, "skills")    # agent 技能
MEM_AGENT_MEMS = os.path.join(MEM_AGENT_DIR, "memories")    # agent 经验


os.makedirs(WORKSPACE_DIR, exist_ok=True)
os.makedirs(MEMORY_DIR, exist_ok=True)

os.makedirs(MEM_RESOURCES_DIR, exist_ok=True)

os.makedirs(MEM_USER_DIR, exist_ok=True)

os.makedirs(MEM_AGENT_SKILLS, exist_ok=True)
os.makedirs(MEM_AGENT_MEMS, exist_ok=True)

os.makedirs(MEM_DAILY_LOGS, exist_ok=True)


# 黑名单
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
# 工作区
WORK_SPACE = {
    "read_limit": WORKSPACE_DIR,
    "write_limit": WORKSPACE_DIR,
}

# 白名单
ALLOWED_COMMANDS = [
    "python", "dir", "ls", "start", "echo", "type",
    "cat", "mkdir", "copy", "move",
]

# 禁止读写的文件或目录
PROTECTED_NAMES = ["core", "app.py", "graph.py", "config.py", "mcp_servers"]

TIME_LIMIT=30


# 用于测试路径是否正确的函数
def test():
    print("BASE_DIR:", BASE_DIR)
    print("CORE_DIR:",CORE_DIR)

if __name__ == '__main__':
    test()