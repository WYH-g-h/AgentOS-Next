import os
import json
import uuid
import shutil
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, SystemMessage
from config import (
    BASE_DIR,
    MEMORY_DIR,
    MEM_USER_DIR,
    MEM_DAILY_LOGS,
    MEM_RESOURCES_DIR,
    MEM_AGENT_DIR,
    MEM_AGENT_SKILLS,
    MEM_AGENT_MEMS,
    MEM_AGENT_LESSONS,
    OUTPUTS_DIR,
    MCP_REGISTRY_FILE,
    AGENT_CONF,
)


class MemoryManager:
    def __init__(self):
        # 核心文件路径定义
        self.sessions_dir = os.path.join(MEMORY_DIR, "sessions")
        self.traces_dir = os.path.join(MEMORY_DIR, "traces")

        self._init_directories()    # 建目录
        self._init_basic_files()    # 初始化索引
        self._sync_seed_skills()    # 元技能注入

    def _init_directories(self):
        """建全所有记忆文件夹（取代了 config.py 里的 os.makedirs）"""
        dirs = [
            MEMORY_DIR,
            MEM_USER_DIR,
            MEM_DAILY_LOGS,
            MEM_RESOURCES_DIR,
            MEM_AGENT_DIR,
            MEM_AGENT_SKILLS,MEM_AGENT_MEMS,MEM_AGENT_LESSONS,
            self.sessions_dir,self.traces_dir,
            OUTPUTS_DIR,
        ]
        for d in dirs:
            os.makedirs(d, exist_ok=True)

    def _init_basic_files(self):
        """物理兜底：只建默认的数据文件（如果不存在才创建，绝不覆盖已有内容）"""
        files_to_init = {
            os.path.join(MEM_USER_DIR, "profile.md"): "# 👤 用户画像\n\n- 暂无记录。\n",
            os.path.join(MEM_USER_DIR, "preferences.md"): "# 🎯 用户偏好\n\n- 暂无记录。\n",
            os.path.join(MEMORY_DIR, "index.md"): """# 🧠 记忆库总索引 (Memory Master Index)

## 1. 用户画像与偏好 (user/)
- 包含：`user/profile.md` (基本信息), `user/preferences.md` (沟通偏好)。

## 2. Agent 自身经验 (agent/)
- 包含：`agent/skills/` (技能库), `agent/lessons/` (经验教训), `agent/memories/` (长期事实与长任务进度)。

## 3. 外部知识与资源 (resources/)
- 当前资源子索引：请查阅 `resources/index.md`。

## 4. 每日日志 (daily_logs/)
- 按 YYYY-MM-DD.md 格式存放。
（提示：为保持上下文精简，此处仅为顶层导航。若需查找具体文件，请先查看子目录下的 index.md）
""",
            # 分区子索引
            os.path.join(MEM_RESOURCES_DIR, "index.md"): "# 📂 外部资源索引\n\n- 暂无资料。\n",
            os.path.join(MEM_AGENT_MEMS, "index.md"): "# 🧠 长期事实索引\n\n- 暂无记录。\n",
            os.path.join(MEM_AGENT_LESSONS, "index.md"): "# 💡 经验教训索引\n\n- 暂无记录。\n",
        }

        for filepath, default_content in files_to_init.items():
            if not os.path.exists(filepath):
                os.makedirs(os.path.dirname(filepath), exist_ok=True)
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(default_content)

        if not os.path.exists(MCP_REGISTRY_FILE):
            with open(MCP_REGISTRY_FILE, "w", encoding="utf-8") as f:
                json.dump({}, f, ensure_ascii=False, indent=2)

    def _sync_seed_skills(self):
        """将代码库根目录的种子技能库，增量同步到工作区（只补缺，不覆盖）"""
        seed_dir = os.path.join(BASE_DIR, "skills")
        target_dir = MEM_AGENT_SKILLS

        if not os.path.exists(seed_dir):
            return

        for skill_name in os.listdir(seed_dir):
            src_skill = os.path.join(seed_dir, skill_name)
            dst_skill = os.path.join(target_dir, skill_name)
            if os.path.isdir(src_skill) and not os.path.exists(dst_skill):
                try:
                    shutil.copytree(src_skill, dst_skill)
                    print(f"  -> 🌱 [记忆库] 已注入种子技能: {skill_name}")
                except Exception as e:
                    print(f"  -> ⚠️ [记忆库] 注入种子技能 {skill_name} 失败: {e}")

    # ==========================================
    # 会话管理 (Session Management)
    # ==========================================
    def list_sessions(self) -> list:
        """获取所有会话列表，按修改时间倒序"""
        sessions = []
        for filename in os.listdir(self.sessions_dir):
            if filename.endswith(".json"):
                filepath = os.path.join(self.sessions_dir, filename)
                mtime = os.path.getmtime(filepath)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                        name = data.get("name", "未命名对话")
                except:
                    name = "未命名对话"

                sessions.append({
                    "id": filename.replace(".json", ""),
                    "name": name,
                    "mtime": mtime
                })
        sessions.sort(key=lambda x: x["mtime"], reverse=True)
        return sessions

    def create_session(self, name="新对话") -> str:
        """创建一个新会话，返回它的 UUID"""
        session_id = str(uuid.uuid4())
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        data = {"name": name, "history": []}
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return session_id

    def delete_session(self, session_id: str):
        """删除会话及对应的轨迹文件"""
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        if os.path.exists(filepath):
            os.remove(filepath)

        trace_path = os.path.join(self.traces_dir, f"trace_{session_id}.json")
        if os.path.exists(trace_path):
            os.remove(trace_path)

    def load_session_history(self, session_id: str) -> list:
        """读取指定会话的纯文本历史"""
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        if not os.path.exists(filepath):
            return []
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return [
                    HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"])
                    for m in data.get("history", [])
                ]
        except:
            return []

    def save_session_history(self, session_id: str, messages: list):
        """保存指定会话的纯文本历史"""
        if not messages:
            return
        from core.context_manager import context_mgr
        filepath = os.path.join(self.sessions_dir, f"{session_id}.json")
        # 如果文件不存在（第一次发消息），才真正初始化 JSON 结构
        if not os.path.exists(filepath):
            data = {"name": "新对话", "history": []}
        else:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)

        history = []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                history.append({"role": "user", "content": msg.content})
            elif isinstance(msg, AIMessage) and msg.content:
                history.append({"role": "assistant", "content": msg.content})

        # 按 token 预算从后往前保留（budget 取 AGENT_CONF 的一半给会话存档）
        budget = AGENT_CONF["history_token_budget"] // 2
        kept = []
        used = 0
        for item in reversed(history):
            t = context_mgr._count_tokens(item["content"])
            if used + t > budget:
                break
            kept.append(item)
            used += t
        kept.reverse()
        data["history"] = kept

        if data.get("name") == "新对话" and kept and kept[0]["role"] == "user":
            data["name"] = kept[0]["content"][:10] + "..."

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    # ==========================================
    # 轨迹调试管理 (Execution Trace)
    # ==========================================
    def save_execution_trace(self, session_id: str, messages: list):
        """保存指定会话的全量执行轨迹（用于 Debug）"""
        if not messages:
            return

        data = []
        for msg in messages:
            if isinstance(msg, SystemMessage):
                continue

            item = {
                "role": "user" if isinstance(msg, HumanMessage) else (
                    "assistant" if isinstance(msg, AIMessage) else "tool"),
                "content": getattr(msg, "content", "")
            }
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                item["tool_calls"] = msg.tool_calls
            if isinstance(msg, ToolMessage):
                item["tool_call_id"] = msg.tool_call_id

            data.append(item)

        trace_file = os.path.join(self.traces_dir, f"trace_{session_id}.json")
        with open(trace_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


# 全局单例
memory_mgr = MemoryManager()