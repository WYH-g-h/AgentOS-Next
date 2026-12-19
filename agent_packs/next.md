```
agent_packs/
└── coder/
    ├── profile.json          # 必须：name / display_name / model / allowed_tools / sandbox_level / workspace_subdir / system_prompt 等
    ├── skills/               # 可选：该 pack 的技能（同步到 workspace/memory/agent/skills/ 或按 profile 域扫）
    ├── tools.py              # 可选：@tool 定义（放 mcp_servers 子进程？还是 pack 独立子进程？）
    ├── hooks.py              # 可选：@hook（pack 专属钩子）
    └── prompt.md             # 可选：pack 专属系统提示词片段
```
# 注册/加载：

1. scan_and_load("agent_packs")（bootstrap 里加 packages=("plugins", "agent_packs")），扫描各 pack 的 profile.json → 注册 @service("profile.<name>") 或 ProfileService 收集。

2. tools.py 如果 @tool：不能在主进程注册（工具在 mcp_servers 子进程）。所以 pack 的 tools.py 要么走“独立 MCP server”（每个 pack 一个 mcp_server 入口？复杂），要么 pack 的 tools 就是 mcp_servers/ 里的（工具全局，profile 用 allowed_tools 白名单过滤）。建议 pack 的 tools 不做独立工具，靠 profile.allowed_tools 从全局 9 工具 + 外部 MCP 里筛。

3. hooks.py：pack 专属钩子（@hook 在主进程，pack 加载时注册）。可选，先不做。

4. skills/：pack 技能放 workspace/memory/agent/skills/（全局）或 workspace/memory/profiles/<name>/skills/（profile 专属），由 PromptProvider 按 profile.skill_domains 过滤。建议 pack 技能就是普通技能目录，profile 的 skill_domains 决定扫哪。

# profile 生效点：

1. ToolProvider.get_tools() 按 profile.allowed_tools 过滤。

2. PromptProvider 按 profile.system_prompt + profile.skill_domains + profile.inject_memory_index。

3. LocalSandbox 按 profile.sandbox_level（strict/normal/creative）。

4. llm.base 按 profile.model（需要 LLMProvider 多模型，当前 llm.base 单例 IS_CLOUD 二选一——要多模型得改）。

5. engine.get_config 的 thread_id 或 session_meta 绑 profile。