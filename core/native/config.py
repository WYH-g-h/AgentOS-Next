# core/native/config.py
"""
原生引擎配置。分区：
1. 模式选择（IS_CLOUD）
2. 提示词（PROMPTS）
3. 上下文/工具预算（MODE_CONFIG / NATIVE_CONF）
4. 运行时执行策略（TIME_LIMIT / MAX_AGENT_STEPS / SENSITIVE_KEYS）
"""
import os


# ==========================================
# 1. 模式选择
# ==========================================

def _is_cloud() -> bool:
    raw = os.environ.get("USE_CLOUD_MODEL", "true").strip().lower()
    return raw in ("1", "true", "yes", "on")


IS_CLOUD = _is_cloud()
CURRENT_MODE = "cloud" if IS_CLOUD else "local"


# ==========================================
# 2. 提示词
# ==========================================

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
7. **扩展能力**：需要更多 CLI 命令或 API 域名时，直接编辑 `memory/sandbox_policy.json`，在 `extra_allowed_commands` / `extra_allowed_domains` 中追加（只增不减，黑名单不可绕过）。
8. **安装插件**：需要外部 MCP 插件时，直接编辑 `memory/mcp_registry.json` 追加配置（格式 `{"name": {"command": "...", "args": [...], "transport": "stdio"}}`），下一轮自动生效。
9. **建模/产出任务**：完成并保存/导出后直接 `finish_task` 汇报，不要在 `execute_blender_code` 里反复自检网格（法线/非流形/体积/连通分量/边界框/重复顶点等）。除非用户明确要求“检查模型质量”，否则不要自检——确认文件保存成功就够了。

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


# ==========================================
# 3. 上下文/工具预算（按模式）
# ==========================================

MODE_CONFIG = {
    "cloud": {
        "history_token_budget": 100000,
        "inject_memory_index": True,
        "index_max_chars": 1000,
        "max_tools_per_turn": 15,
        "tool_output_limit": 15000,
        "recursion_limit": 60,
        "prompt_limit": 4000,
        "system_prompt": PROMPTS["system_prompt"],
    },
    "local": {
        "history_token_budget": 3000,
        "inject_memory_index": False,
        "index_max_chars": 0,
        "max_tools_per_turn": 2,
        "tool_output_limit": 1000,
        "recursion_limit": 30,
        "prompt_limit": 1000,
        "system_prompt": PROMPTS["system_prompt_local"],
    },
}

NATIVE_CONF = MODE_CONFIG[CURRENT_MODE]


# ==========================================
# 4. 运行时执行策略
# ==========================================

# 单次工具/命令执行超时（秒）
TIME_LIMIT = int(os.environ.get("AGENT_TIME_LIMIT", "120"))

# Agent 软步数上限（should_continue 用）
MAX_AGENT_STEPS = int(os.environ.get("AGENT_MAX_STEPS", "25"))

# 子进程环境变量脱敏清单（mcp_client 启动子进程时 pop 掉）
SENSITIVE_KEYS = tuple(
    k.strip()
    for k in os.environ.get("AGENT_SENSITIVE_KEYS", "").split(",")
    if k.strip()
) or ("GITHUB_TOKEN", "WEATHER_API_KEY", "DEEPSEEK_API_KEY")