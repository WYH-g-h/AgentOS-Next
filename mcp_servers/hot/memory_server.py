import sys
import os

# 路径劫持
from config import BASE_DIR,MEMORY_BASE_DIR
from core.memory_manager import memory_mgr

def recall_user_memory(query: str, k: int = 5) -> str:
    """检索用户长期记忆。"""
    res = memory_mgr.search_user_memory(query, k)
    return f"🧠 检索结果：\n{res}" if res else "未找到相关记忆。"


def read_recent_events(lines: int = 5) -> str:
    """
    读取暖记忆（事件时间线）中最近的几条记录。
    当用户问“我们最近聊了什么”、“刚刚做了什么”时，可以使用此工具。

    :param lines: 要读取的最近几条记录数量，默认 5
    """
    log_file = os.path.join(MEMORY_BASE_DIR, "episodic_log.md")
    if not os.path.exists(log_file):
        return "暖记忆（事件日志）为空。"

    try:
        with open(log_file, 'r', encoding='utf-8') as f:
            all_lines = f.readlines()
            recent_lines = all_lines[-lines:] if len(all_lines) >= lines else all_lines
            if not recent_lines:
                return "暂无事件记录。"
            return "📅 最近的事件时间线：\n" + "".join(recent_lines)
    except Exception as e:
        return f"读取失败: {e}"


#RAG 工具
def ingest_local_document(filepath: str) -> str:
    """将本地文件存入 RAG 知识库。"""
    print(f"  -> [RAG] 解析入库: {filepath}", file=sys.stderr)
    return memory_mgr.ingest_document(filepath)

def query_local_knowledge(query: str, k: int = 3) -> str:
    """检索 RAG 文档知识库。"""
    print(f"  -> [RAG] 检索知识: {query}", file=sys.stderr)
    return memory_mgr.search_doc_knowledge(query, k)