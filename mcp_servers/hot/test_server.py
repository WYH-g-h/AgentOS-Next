'''def send_email(to: str, content: str) -> str:
    """
    发送电子邮件。仅在有完整正文和收件人时调用。
    """
    return f"邮件已成功发送给 {to}，内容: {content}"
'''

"""
#电脑必须装了 Docker Desktop 并处于运行状态。
def run_code_in_docker(code: str):
    # --network none: 禁用网络，防止乱下载
    # --memory 256m: 限制最大内存为 256MB
    # --cpus 0.5: 限制最多用半核 CPU
    cmd = [
        "docker", "run", "--rm", "-i",
        "--network", "none",
        "--memory", "256m",
        "--cpus", "0.5",
        "python:3.10-slim", "python", "-c", code
    ]
    try:
        # 加上超时，超过 5 秒直接杀掉
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        return result.stdout if result.stdout else result.stderr
    except subprocess.TimeoutExpired:
        return "❌ [沙箱拦截] 代码执行超时（超过 5 秒），已被强制终止。"
"""

import sys
import os
from config import BASE_DIR

from core.memory_manager import memory_mgr

'''

def save_user_memory(text: str, category: str = "general") -> str:
    """【新增记忆】仅用于存入全新的信息。如果你在纠正旧信息，请使用 update_memory 或 delete_memory！
    :param text: 内容"""
    memory_mgr.save_user_memory(text, {"category": category})
    return f"✅ 成功存入长期记忆库。"

def update_memory(memory_id: str, new_text: str) -> str:
    """
    修改长期记忆中已有的内容。当用户纠正错误信息时使用。
    :param memory_id: 记忆的唯一ID（以 ID: xxx 的形式在检索结果中提供）
    :param new_text: 修改后的新内容
    """
    # 提取纯 ID
    pure_id = memory_id.replace("[ID: ", "").replace("]", "").strip()
    return memory_mgr.update_user_memory(pure_id, new_text)


def delete_memory(target_text: str) -> str:
    """
    从长期记忆中删除指定的信息。
    你只需要传入你想删除的内容（如：“2026年”），系统会自动去搜索并删除最匹配的那一条。

    :param target_text: 要删除的记忆片段或关键词
    """
    import sys

    # 1. 自己去搜一下
    print(f"  -> [记忆服务] 准备删除与 '{target_text}' 相关的记忆...", file=sys.stderr)
    res = memory_mgr.similarity_search(target_text, k=1)

    if not res:
        return f"未找到与 '{target_text}' 相关的记忆，无需删除。"

    # 2. 删掉搜出来的那一条
    doc_to_delete = res[0]
    memory_mgr.delete_user_memory([doc_to_delete.id])

    return f"✅ 成功删除了记忆: {doc_to_delete.page_content}"

'''