import os
import sys

# 定位当前文件所在文件夹，并以该文件夹为坐标原点
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

CORE_DIR=os.path.join(BASE_DIR,'core')
SKILLS_DIR = os.path.join(BASE_DIR, 'skills')
MCP_SERVER_DIR=os.path.join(BASE_DIR,'mcp_servers')

MEMORY_BASE_DIR = os.path.join(BASE_DIR, 'memorys')

DB_DIR = os.path.join(MEMORY_BASE_DIR,'memory_db')
RAG_DB=os.path.join(BASE_DIR, "memorys", "rag_db")

WORKSPACE_DIR = os.path.join(BASE_DIR, "workspace")

os.makedirs(WORKSPACE_DIR, exist_ok=True)
os.makedirs(MEMORY_BASE_DIR, exist_ok=True)
os.makedirs(DB_DIR, exist_ok=True)
os.makedirs(RAG_DB,exist_ok=True)

# 外部插件包
EXTERNAL_MCP_SERVERS = {
    "filesystem": {
        "command": "npx.cmd",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", WORKSPACE_DIR],
        "transport": "stdio",
    },
}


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
    "dir", "ls", "echo", "type", "cat", "ping", "ipconfig", "systeminfo", "python",
    "mkdir", "touch", "copy", "move", "cd" , "start",
]

# 禁止读写的文件或目录
PROTECTED_NAMES = ["core", "app.py", "graph.py", "config.py", "mcp_client.py"]

# 用于测试路径是否正确的函数
def test():
    print("BASE_DIR:", BASE_DIR)
    print("CORE_DIR:",CORE_DIR)
    print("MCP_SERVER_DIR:",MCP_SERVER_DIR)
    print("SKILLS_DIR:", SKILLS_DIR)
    print("DB_DIR:",DB_DIR)
    print("MEMORY_BASE_DIR:",MEMORY_BASE_DIR)
    print("RAG_DB_PATH:", RAG_DB)

if __name__ == '__main__':
    test()