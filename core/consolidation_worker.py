import json
import os
import time
import threading
import hashlib
from langchain_ollama import ChatOllama
from core.memory_manager import memory_mgr
from config import BASE_DIR

from pydantic import BaseModel, Field
from typing import Literal

class MemoryEvent(BaseModel):
    """记忆事件的数据结构"""
    content: str = Field(description="具体的记忆内容或事实描述，例如：用户喜欢红色")
    event_type: Literal["fact", "event", "preference", "profile", "action"] = Field(description="类型：事实/事件/偏好")
    timestamp: float = Field(default_factory=time.time, description="发生时间的时间戳")
    source: str = Field(default="chat", description="来源，比如对话、工具")
class ConsolidationWorker:
    def __init__(self, interval=120):  # 每 2 分钟扫一次
        self.interval = interval
        self.hot_memory_file = os.path.join(BASE_DIR, "memorys", "hot_memory.json")
        self.episodic_log = os.path.join(BASE_DIR, "memorys", "episodic_log.md")
        self.state_file = os.path.join(BASE_DIR, "memorys", "worker_state.json")
        self.llm = ChatOllama(model="qwen2.5:3b", temperature=0)
        self.is_running = False
        self.extracted_facts = set()

    def start(self):
        if not self.is_running:
            self.is_running = True
            threading.Thread(target=self._run_loop, daemon=True).start()
            print("[后台工人] 定时提炼线程已启动。")

    def _run_loop(self):
        while self.is_running:
            time.sleep(self.interval)
            self._process_history()

    def _get_hash(self, text):
        return hashlib.md5(text.encode('utf-8')).hexdigest()

    def _process_history(self):
        # 1. 读取历史
        with open(self.hot_memory_file, 'r', encoding='utf-8') as f:
            history = json.load(f)
        if not history: return

        # 2. 读取已处理的哈希集合
        processed_hashes = set()
        if os.path.exists(self.state_file):
            with open(self.state_file, 'r') as f:
                processed_hashes = set(json.load(f).get("processed_hashes", []))

        # 3. 找出未处理的最新对话
        conversation_text = ""
        new_hashes = []
        for item in history:
            content_hash = self._get_hash(item['content'])
            if content_hash not in processed_hashes:
                conversation_text += f"{item['role']}: {item['content']}\n"
                new_hashes.append(content_hash)

        if not conversation_text.strip(): return
        if len(conversation_text) > 2000:
            conversation_text = conversation_text[-2000:]

        print(f"\n[后台工人] 正在异步提炼新对话事实...")

        prompt = f"""你是一个极度挑剔的信息提取员。
请阅读下面的对话记录。

【提取规则】：
1. 对用户（user）：只提取用户的【个人属性】，包括姓名、职业、偏好、习惯等。
2. 对代理（assistant）：只提取【实际执行的客观动作结果】（比如“读取了config.py文件”、“成功发送了邮件”）。严禁提取代理的长篇总结、建议、报错解释。
3. 绝对不要提取：工具报错、网络超时、系统故障、AI 的自我介绍、AI 的功能列表。
4. 如果整段对话都是闲聊、报错排查、无实质结果，请直接输出 NONE。

【输出格式】：
如果提取到了信息，请按下面格式逐行输出（不要编号）：
[类型] 内容
（类型只能是：PROFILE / PREFERENCE / ACTION / FACT / EVENT）

对话记录：
{conversation_text}
"""
        try:
            result = self.llm.invoke(prompt).content.strip()
            print(f"  -> [后台工人] 3B模型提炼结果: {result}")

            if result != "NONE" and result:
                facts = [line.strip() for line in result.split('\n') if line.strip()]
                for fact in facts:
                    event_type = "fact"
                    content = fact

                    # 🌟 增加 PROFILE 和 ACTION
                    for prefix in ["[FACT]", "FACT", "[PREFERENCE]", "PREFERENCE",
                                   "[EVENT]", "EVENT", "[PROFILE]", "PROFILE",
                                   "[ACTION]", "ACTION"]:
                        if fact.upper().startswith(prefix):
                            t = prefix.strip("[]").lower()
                            if "pref" in t:
                                event_type = "preference"
                            elif "event" in t:
                                event_type = "event"
                            elif "profile" in t:
                                event_type = "profile"
                            elif "action" in t:
                                event_type = "action"
                            content = fact[len(prefix):].strip()
                            break

                    # 核心魔法：不仅用向量查，还用内存集合去重
                    if content in self.extracted_facts:
                        print(f"  -> [后台工人] 发现本轮重复，跳过: {content}")
                        continue

                    # 查重向量库 (阈值放宽到 0.4)
                    results = memory_mgr.user_memory.similarity_search_with_score(content, k=1)
                    if results:
                        old_content, score = results[0]
                        if score < 0.4:
                            print(f"  -> [后台工人] 发现历史语义重复，跳过 (距离: {score:.2f})")
                            self.extracted_facts.add(content)  # 记住了，下次直接跳
                            continue

                    # 写入并加入内存集合
                    self.extracted_facts.add(content)

                    # 2. 没重复，存入冷记忆 Chroma
                    memory_mgr.save_user_memory(content, metadata={"source": "background_worker", "type": event_type})

                    # 3. 写入暖记忆 Markdown
                    event = MemoryEvent(content=content, event_type=event_type, source="background_worker")
                    with open(self.episodic_log, 'a', encoding='utf-8') as ef:
                        time_str = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(event.timestamp))
                        ef.write(f"- [{time_str}] [{event.event_type.upper()}] {event.content}\n")
            # 4. 更新游标，把新处理的哈希全存进去
            if new_hashes:
                processed_hashes.update(new_hashes)
                with open(self.state_file, 'w') as f:
                    json.dump({"processed_hashes": list(processed_hashes)}, f)

        except Exception as e:
            print(f"[后台工人] 提炼失败: {e}")


worker = ConsolidationWorker()