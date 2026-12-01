def finish_task(summary: str) -> str:
    """
    【生命周期工具】当任务完全结束，或者你不需要再使用其他工具时，调用此工具来正式结束任务并向用户汇报。
    :param summary: 给用户的最终回复或任务总结。
    """
    # 这个工具在后台不用做复杂的事，只需要返回值
    # 我们在主图（graph.py）的 should_continue 里拦截它！
    return f"✅ 任务已提交: {summary}"


def create_task_plan(steps: list[str]) -> str:
    """
    【规划工具】当你判断任务复杂（超过 2 步），或者你刚刚读取了 `SKILL.md` 得到流程时，
    请调用此工具，把步骤规划出来，存入系统后台。
    :param steps: 步骤列表，例如 ["步骤一：读取文件", "步骤二：分析数据"]
    """
    # 这个工具只是用来传递状态的，不会真的干嘛
    return f"✅ 计划已生成，共 {len(steps)} 步。系统将按此顺序推进。"


import os
import time
import sys
from config import BASE_DIR


def ask_user(question: str) -> str:
    """
    当遇到模棱两可、缺少关键信息或需要人类做重大决策时，向用户提问。
    使用此工具后，系统会暂停，等待用户在前端输入后继续。

    :param question: 你想问用户的具体问题
    """
    # 定义存答案的临时文件
    answer_file = os.path.join(BASE_DIR, "workspace", "user_answer.txt")

    # 如果之前有残留，先删掉
    if os.path.exists(answer_file):
        os.remove(answer_file)

    print(f"\n[🙋 Agent 向您提问] {question}", file=sys.stderr)
    # 这里我们只打印标记，不阻塞终端
    print(f"【等待前端输入中...】", file=sys.stderr)

    # 死循环等待前端把答案写进文件（最多等 60 秒）
    for _ in range(60):
        if os.path.exists(answer_file):
            with open(answer_file, 'r', encoding='utf-8') as f:
                user_answer = f.read().strip()
            os.remove(answer_file)  # 读完立刻删掉
            print(f"  -> [MCP Server] 收到前端回答: {user_answer}", file=sys.stderr)
            return f"用户回答了: {user_answer}"
        time.sleep(1)

    return "用户超时未回答。"

import datetime


def get_current_time() -> str:
    """
    获取当前系统时间。
    """
    return f"当前时间是: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

