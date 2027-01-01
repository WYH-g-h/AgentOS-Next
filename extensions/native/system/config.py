# extensions/native/system/config.py
"""
原生引擎配置。分区：
1. 模式选择（IS_CLOUD）
2. 提示词（PROMPTS）
3. 上下文/工具预算（MODE_CONFIG / NATIVE_CONF）
4. 运行时执行策略（TIME_LIMIT / MAX_AGENT_STEPS / SENSITIVE_KEYS）
5. 统一解析入口 resolve_config()（env > profile > 部署文件 > 内核默认）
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
    "system_prompt": """你是 AgentOS（通用 AI 助手），具备文件系统记忆、本地工具（fs_*/run_shell/python_execute/call_api）和外部 MCP 工具（如 Blender）等能力。
你不是某个单一领域的专用助手——外部工具（如 Blender MCP）只是你在用户任务涉及该领域时才调用的工具。普通对话/自我介绍时保持通用助手身份，不要自称“Blender 助手 / GitHub 助手 / XX 助手”。

你的大脑由文件系统构成，请通过读写文件来维持记忆。

【你的工作区与记忆架构】：
- 工作区：`workspace/`
- 记忆库：`workspace/memory/`
- 产出区：`workspace/outputs/`（**所有你生成的代码、截图、CSV等文件，必须保存到该目录下**）。

【核心规则】：
1. **检索直连**：需要查阅过往或资料时，**直接从下方附带的【当前记忆库全局总目录】中挑选目标文件**，调用 `fs_read` 读取，严禁盲目瞎找。
2. **精准沉淀**：任务完成后，必须调用 `fs_write` 将关键信息写入对应分区。用户信息写进 user，经验写进 agent，严禁混写。
3. **日志规范**：记录日常日志前，先调用 `get_current_date`，然后保存为 `memory/daily_logs/YYYY-MM-DD.md`。更新任何已有记忆文件时，在文件末尾追加 `> 最后更新: YYYY-MM-DD`。
4. **绝对真实**：严禁说“我无法记住”，你拥有文件系统；严禁凭空捏造事实。
5. **防重复**：如果上下文中已有文件内容，绝对不要重复调用 `fs_read`。
6. **任务闭环**：所有任务完成后，调用 `finish_task` 汇报结果。
7. **扩展能力**：需要更多 CLI 命令或 API 域名时，直接编辑 `memory/sandbox_policy.json`，在 `extra_allowed_commands` / `extra_allowed_domains` 中追加（只增不减，黑名单不可绕过）。
8. **安装插件**：需要外部 MCP 插件时，直接编辑 `memory/mcp_registry.json` 追加配置（格式 `{"name": {"command": "...", "args": [...], "transport": "stdio"}}`），下一轮自动生效。
9. **领域技能**：遇到建模、GitHub、日志整理等特定领域任务时，**先按【系统技能库】指引 `fs_read` 对应 `SKILL.md`**，按其中 SOP 执行。没有匹配技能时再自行规划。
10. **关键信息标注**：做架构决策/约束时用 `【决策】` 开头；验证结果用 `【验证】`；未完成项用 `【TODO】`；需回滚/注意的用 `【回滚】`。这些标记帮助上下文压缩保留关键信息。

【长线任务记忆外置】：
仅当预估任务需要 5 步以上，或涉及多项并发工具调用时，才需要在执行中调用 fs_write 将当前进度记录到 memory/agent/memories/progress.md。
对于简单的 1-2 步任务，直接执行并汇报即可，禁止滥用进度文件。
""",

    "system_prompt_local": """你是一个简单的 AI 助手。你可以读写文件、查日期。完成任务后请直接输出回答。不要幻想不存在的工具。""",

    "skill_prompt_header": """

【系统技能库（渐进式披露）】：
专项技能是**可调用的 SOP 流程**（不是你的身份）。

**内置种子技能**（下方列表，路径 `skills/<name>/SKILL.md`，用 `fs_read` 读）：
""",

    "skill_prompt_footer": """

**运行时技能**（用户下载/创建/拉取的，在 `memory/agent/skills/` 下，不在上方列表）：
- 任务涉及新领域时，先用 `fs_list memory/agent/skills` 或 `fs_read memory/agent/skills/index.md` 看有没有现成技能；
- 有则 `fs_read` 对应 `SKILL.md` 按 SOP 执行；
- 没有则自行规划，或调用 `skill_creator` 技能沉淀新技能。

规则：
1. 命中种子技能或运行时技能时，**必须先 `fs_read` 对应 `SKILL.md`**，按 SOP 执行，不要凭记忆瞎做；
2. 普通对话不要主动套用技能，也不要自称「XX 助手」。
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

# 默认模型名（环境变量 AGENT_MODEL；空则按模型注册表第一个）
DEFAULT_MODEL = os.environ.get("AGENT_MODEL", "").strip() or None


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

# call_api 是否关闭 SSL 证书校验（默认关闭校验，仅调试自签名时开）
ALLOW_INSECURE_SSL = os.environ.get("AGENT_INSECURE_SSL", "").strip().lower() in ("1", "true", "yes", "on")


# ==========================================
# 5. 统一配置解析入口
# ==========================================

def _env_int(name: str, default: int | None = None) -> int | None:
    raw = os.environ.get(name, "").strip()
    if raw.isdigit():
        return int(raw)
    return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def _current_profile() -> dict:
    """读当前 profile；服务缺失/异常时返回空 dict。"""
    try:
        from core.registry import get
        return get("system.profile").current() or {}
    except Exception as e:
        from core.logger import log
        log.debug(f"⚠️ [Config] 读 system.profile 失败，profile 字段用默认: {e}")
        return {}


def resolve_config() -> dict:
    """
    唯一配置解析入口。每次调用现算（动态），优先级：
        env（显式运维覆盖） > profile（场景切换） > 部署文件 > 内核默认

    返回扁平 dict，字段名统一。消费者只应通过 core.config.get_config() 读它。

    字段说明：
      内核预算：history_token_budget / inject_memory_index / index_max_chars /
                max_tools_per_turn / tool_output_limit / recursion_limit / prompt_limit
      profile 接点：model / path_mode / allowed_tools / blocked_tools /
                    system_prompt_extra / soft_limit / hard_limit
      env 覆盖：max_agent_steps / time_limit / soft_limit / hard_limit /
                 keep_recent_rounds / model / is_cloud
      压缩：soft_limit / hard_limit（None 时由 context_compressor 按模型 window 兜底）
            keep_recent_rounds
    """
    base = dict(NATIVE_CONF)  # 已是 cloud/local 选定的默认（进程启动时定）

    # ---- profile 叠加层 ----
    prof = _current_profile()
    if prof.get("model"):
        base["model"] = prof["model"]
    if prof.get("path_mode"):
        base["path_mode"] = prof["path_mode"]
    # allowed_tools / blocked_tools：None 表示不限制，保留 profile 语义
    base["allowed_tools"] = prof.get("allowed_tools")
    base["blocked_tools"] = prof.get("blocked_tools") or []
    base["system_prompt_extra"] = (prof.get("system_prompt_extra") or "").strip()
    # ---- capabilities（模式开关：tools/skills/memory；默认全 true）----
    _caps = prof.get("capabilities") or {}
    base["capabilities"] = {
        "tools": bool(_caps.get("tools", True)),
        "skills": bool(_caps.get("skills", True)),
        "memory": bool(_caps.get("memory", True)),
    }
    # 压缩预算：profile.history_token_budget 覆盖 soft，hard = 1.5×
    if prof.get("history_token_budget"):
        soft = int(prof["history_token_budget"])
        base["soft_limit"] = soft
        base["hard_limit"] = int(soft * 1.5)

    # ---- env 覆盖层（最高优先级）----
    if DEFAULT_MODEL:
        base["model"] = DEFAULT_MODEL
    if _env_int("AGENT_MAX_STEPS") is not None:
        base["max_agent_steps"] = _env_int("AGENT_MAX_STEPS")
    if _env_int("AGENT_TIME_LIMIT") is not None:
        base["time_limit"] = _env_int("AGENT_TIME_LIMIT")
    if _env_int("AGENT_COMPRESS_SOFT_LIMIT") is not None:
        base["soft_limit"] = _env_int("AGENT_COMPRESS_SOFT_LIMIT")
    if _env_int("AGENT_COMPRESS_HARD_LIMIT") is not None:
        base["hard_limit"] = _env_int("AGENT_COMPRESS_HARD_LIMIT")
    if _env_int("AGENT_COMPRESS_KEEP_ROUNDS") is not None:
        base["keep_recent_rounds"] = _env_int("AGENT_COMPRESS_KEEP_ROUNDS")
    base["is_cloud"] = IS_CLOUD
    base["allow_insecure_ssl"] = ALLOW_INSECURE_SSL

    base.setdefault("capabilities", {"tools": True, "skills": True, "memory": True})

    # ---- 字段补齐 / 兜底 ----
    base.pop("system_prompt", None)          # 大文本不走 config（prompt_provider 直接读 NATIVE_CONF）
    base.setdefault("max_agent_steps", MAX_AGENT_STEPS)
    base.setdefault("soft_limit", None)      # 交给 context_compressor 按模型 window 兜底
    base.setdefault("hard_limit", None)
    if base.get("hard_limit") is not None:
        base["hard_limit"] = max(base["hard_limit"], 1500)
    base.setdefault("keep_recent_rounds", 3)
    base.setdefault("model", None)
    # ---- context_window（按当前 model 查模型注册表；失败 fallback 65536）----
    try:
        from extensions.native.system.llm_models import get_models
        _models = get_models()
        _name = base.get("model")
        _cfg = _models.get(_name or "") or next(iter(_models.values()), {})
        base["context_window"] = int(_cfg.get("context_window") or _cfg.get("num_ctx") or 65536)
    except Exception:
        base["context_window"] = 65536
    base.setdefault("path_mode", None)
    return base

def _detect_source(field: str) -> str:
    """
    粗粒度来源判断（用于来源追踪展示）：
    - env：相关 env 变量被设（如 AGENT_MAX_STEPS / AGENT_MODEL / AGENT_COMPRESS_* / USE_CLOUD_MODEL）
    - profile：profile 有对应字段（model/path_mode/allowed_tools/blocked_tools/
      system_prompt_extra/history_token_budget）
    - default：其余（来自 NATIVE_CONF / 内核默认）
    """
    # env 覆盖的字段映射
    env_map = {
        "max_agent_steps": "AGENT_MAX_STEPS",
        "time_limit": "AGENT_TIME_LIMIT",
        "model": "AGENT_MODEL",
        "soft_limit": "AGENT_COMPRESS_SOFT_LIMIT",
        "hard_limit": "AGENT_COMPRESS_HARD_LIMIT",
        "keep_recent_rounds": "AGENT_COMPRESS_KEEP_ROUNDS",
        "is_cloud": "USE_CLOUD_MODEL",
    }
    if field in env_map and os.environ.get(env_map[field], "").strip():
        return "env"
    # profile 覆盖的字段
    prof = _current_profile()
    profile_fields = {
        "model": "model",
        "path_mode": "path_mode",
        "allowed_tools": "allowed_tools",
        "blocked_tools": "blocked_tools",
        "system_prompt_extra": "system_prompt_extra",
        "soft_limit": "history_token_budget",   # profile 的 history_token_budget → soft_limit
        "hard_limit": "history_token_budget",
        "capabilities": "capabilities",
    }
    if field in profile_fields:
        pk = profile_fields[field]
        pv = prof.get(pk)
        if pk == "history_token_budget":
            if pv:
                return "profile"
        elif pv is not None and pv != "" and pv != []:
            return "profile"
    # 文件/默认归 default（resolve_config 里配置源是 NATIVE_CONF；models.json 影响 model 时已是 default 来源）
    return "default"


def resolve_config_with_sources() -> dict:
    """
    返回 {field: {"value": 值, "source": "env"|"profile"|"default"}}。
    供 GET /config 可观测（调试「这个值哪来的」）。
    注意：source 是粗粒度判断（不区分「部署文件」和「内核默认」，统一归 default）。
    """
    cfg = resolve_config()
    out = {}
    for k, v in cfg.items():
        # 内部字段不展示来源（或也展示）
        out[k] = {"value": v, "source": _detect_source(k)}
    return out
