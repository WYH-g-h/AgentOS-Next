# 🤖 AgentOS-Next 项目全景状态报告 (V3.2 精简优化版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

项目彻底抛弃了臃肿的"向量库+后台小模型提炼"架构，全面倒向 **"极简原语 + 文件即记忆 (File as State)"** 的哲学。通过全异步状态机和人类在环（Human-in-the-loop）审批，实现了极高透明度的自主规划、代码编写与自我进化能力。

**V3.2 核心变化（相对 V3.1）**：
1. **上下文缓存真正生效**：系统提示词按 `(index.md mtime, 技能元数据哈希)` 缓存，索引不再被强制双写，KV Cache 命中率显著提升。
2. **防复读机机制重构**：用 `repeat_count`（由 `_calc_repeat_count` 计算最近两条 tool_calls 是否完全相同）替代脆弱的关键词启发式，允许失败重试 1 次，第 2 次重复才强制 end。
3. **审批面板与对话历史同步**：拒绝高危操作后，`reject_msgs` 同时写入图状态和前端 `chat_history`，刷新页面不再出现"图里有、UI 没有"的不一致。
4. **种子技能"只补缺不覆盖"**：`_sync_seed_skills` 改为仅当目标目录不存在时复制，Agent 在工作区对技能的改进不会被下次启动覆盖。
5. **MCP 外部插件惰性加载**：`ensure_external_tools` 在首次 `agent_node` 执行时 `await` 拉取，修复了 V3.1 中"Streamlit event loop 内 `asyncio.run` 被跳过导致插件永不加载"的隐患。
6. **执行器路径统一**：`MCP_REGISTRY_FILE` 统一由 `config.py` 导出（`workspace/memory/mcp_registry.json`），修复 `mcp_plugins.py` 自算路径导致"装完插件读不到"的真 Bug。

## 2. 核心目录架构

AgentOS-Next/
├── core/
│   ├── mcp/                     # MCP 通信目录
│   │   ├── mcp_client.py        # 极简通信底座（含敏感环境变量清洗、超时自恢复）
│   │   ├── mcp_host.py          # 工具调度中心：本地工具 + 外部插件（惰性加载）
│   │   └── mcp_server.py        # 本地工具服务端（自动扫描 mcp_servers/）
│   ├── context_manager.py       # 大管家：上下文切片、记忆注入、系统提示词缓存
│   ├── memory_manager.py        # 记忆底座：初始化文件树、种子技能同步、存读历史
│   └── skill_router.py          # 技能路由：扫描工作区技能库，注入技能元数据
├── mcp_servers/                 # 🌟 核心工具仓库（会被 mcp_server.py 自动注册）
│   ├── native_tools.py          # 文件/系统/API原语：fs_*, run_shell, python_execute, call_api，ask_user，finish_task，get_current_date
│   └── mcp_plugins.py           # 插件管理原语：mcp_list_plugins, mcp_install_plugin
├── skills/                      # 🛡️ 种子技能库（只读副本，新工作区自动播种）
│   ├── skill_creator/           # "创造技能的技能"
│   └── log_compressor/          # "记忆折叠技能"
├── workspace/                   # 🌟 Agent 的唯一数据源（可通过 AGENT_WORKSPACE_DIR 自定义）
│   ├── memory/                  # 🧠 文件即记忆
│   │   ├── index.md             # 全局记忆库总索引（注入 System Prompt，带 mtime 缓存）
│   │   ├── mcp_registry.json    # 动态 MCP 插件注册表（唯一权威路径）
│   │   ├── sessions/            # 各会话的纯文本聊天记录
│   │   ├── traces/              # 全量轨迹（给开发者 Debug 用）
│   │   ├── user/                # 用户画像与偏好
│   │   ├── agent/
│   │   │   ├── skills/          # 运行时技能库（渐进式披露）
│   │   │   ├── lessons/         # 踩坑经验库
│   │   │   └── memories/        # 长期事实与长任务进度 (progress.md)
│   │   ├── resources/           # 外部资料库
│   │   └── daily_logs/          # 每日事件日志
│   └── outputs/                 # 产出区（Agent 生成的代码、截图、CSV 必须落这里）
├── graph.py                     # LangGraph 主图拓扑（全异步 async def）
├── app.py                       # Streamlit 前端 UI（异步流 + 审批拦截 + 拒绝同步）
└── config.py                    # 全局路径、黑白名单、模型环境、API凭证映射、危险工具清单

## 3. 核心机制与实现状态 (V3.2)

### 3.1 深度上下文清洗与 KV Cache 优化
*   **Token 预算截断**：`context_manager.py` 按 `MODE_CONFIG` 动态分配历史预算（云端 12000，本地 3000），从后往前累加，超限即斩断。
*   **记忆动态注入 + 缓存**：`index.md` 每次请求前拼入 System Prompt（限制 1000 字符防爆），但**按 `(index_mtime, skills_hash)` 缓存**——索引不变时零重复计算，KV Cache 高命中。
*   **彻底扁平化工具历史**：将复杂的 `tool_calls` 与 `ToolMessage` 强行转化为纯文本对话（`[调用工具 xxx]` / `执行结果: xxx`），根除 DeepSeek 的 `400 报错`。
*   **孤儿清洗**：`_drop_orphan_tool_results` 丢弃"只有执行结果、没有调用工具"的孤立 AIMessage（窗口截断导致），避免模型困惑。
*   **空值防御**：`_count_tokens(None)` 返回 0，避免 `AIMessage(tool_calls=...)` 无 content 时被误算 3 token。

### 3.2 深度安全沙箱与凭证隔离
*   **执行器剥离与拦截**：`run_shell` 白名单仅限系统命令（剔除 python）；`python_execute` 专用于执行内联 Python，内置高危代码关键字拦截。
*   **凭证隐式注入**：`call_api` 支持调用任意外部 API。密钥由系统环境变量注入，底层自动匹配域名并追加请求头，模型无法窥探。
*   **子进程环境清洗**：启动 `mcp_server` 时，动态剔除 `GITHUB_TOKEN` / `WEATHER_API_KEY` / `DEEPSEEK_API_KEY` 等敏感变量，防止 Agent 通过 `run_shell` 窃取。
*   **MCP 超时自恢复**：`mcp_client` 复用长生命周期 `ThreadPoolExecutor`，超时即 `kill` 子进程并重启，避免锁死。
*   **人类审批（图打断）**：`should_continue` 精准拦截 `DANGEROUS_TOOLS`（`run_shell` / `mcp_install_plugin` / `python_execute` / `call_api`，集中定义在 `config.py`），图在 `approval` 节点挂起等待前端。

### 3.3 防死循环与稳健性
*   **步数硬限制**：`steps > 15` 强制 end。
*   **防复读机**：`repeat_count` 由 `_calc_repeat_count` 基于最近两条 AI tool_calls 是否完全相同计算（返回 2 或 0）。首次重复放行（允许失败重试），`repeat_count >= 2` 强制 end。
*   **工具输出截断**：单次工具返回超 `tool_output_limit` 强制截断，防撑爆上下文。
*   **单轮工具上限**：超过 `max_tools_per_turn` 的调用被替换为"系统强制拦截"提示，引导模型精简步骤。

### 3.4 工作区解耦与开箱即用
*   **环境变量接管**：核心引擎仅通过 `AGENT_WORKSPACE_DIR` 定位工作区，支持任意位置挂载。
*   **种子技能自动落盘**：`MemoryManager` 初始化时，将项目仓库 `skills/` 下的只读元技能 `copytree` 到工作区，**只补缺，不覆盖**——Agent 对技能的改进得以保留。

## 4. 当前高光时刻
1.  **惊为天人的自我进化**：让 Agent 自主写 Python 脚本（Playwright），自主发现超时问题，自主 `time.sleep(8)` 强等待，最终截出百度首页，并将经验写入 `lessons/`。
2.  **优雅的抗上下文截断**：长线任务中，Agent 自动把 `progress.md` 当做"外挂固态硬盘"，完成 10+ 步复杂任务而不"失忆"。
3.  **稳定的长线运行**：`tiktoken` 动态预算 + 全异步架构 + 提示词缓存，告别本地爆显存、云端报 400 的问题。

## 5. 下一步演进规划 (Roadmap to V4.0)
1.  **子代理协作接入 (Sub-Agent)**：把本地 Ollama 封装成 `delegate_task_to_local` 工具，让云端主脑学会"外包"长文本编写任务，实现省钱与算力平衡。
2.  **梦境调度器 (Dream Scheduler)**：引入定时任务，每天凌晨让云端模型读取 `daily_logs`，在后台反思、提炼并覆写 `index.md`。
3.  **梦境记忆折叠**：随着 `lessons` 和 `daily_logs` 膨胀，`log_compressor` 技能已就绪，未来需接入"每周日自动触发"的调度器。
4.  **结构化记忆检索（条件触发）**：当 `memory/` 下文件数 > 100 时，引入 `memory_search` 原语，解析正文第一行标题 + 标签行，按关键词/标签打分返回路径。**当前规模不需要，约定先行**。
5.  **多模态支持**：接入 `llava` 等多模态模型，或利用 DeepSeek 原生文件 API，让 Agent 能直接"看懂"它自己截的图，验证脚本执行结果。

## 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11 (已验证), Linux/macOS (支持), Python 3.12
*   **核心依赖**：`pip install streamlit langgraph langchain-ollama langchain-openai langchain-mcp-adapters nest-asyncio tiktoken pyyaml pydantic`
*   **工作区配置**：
    *   默认工作区为 `./workspace/`
    *   解耦部署时：`export AGENT_WORKSPACE_DIR="/path/to/your/project"`
*   **环境变量（安全注入）**：
    *   `DEEPSEEK_API_KEY`：云端主脑认证
    *   `GITHUB_TOKEN` / `WEATHER_API_KEY` 等：供 `call_api` 自动注入的第三方凭证
    *   切换本地模型：`export USE_CLOUD_MODEL="false"`
*   **启动命令**：`streamlit run app.py`
*   **记忆写入约定**：`memory/` 下的 `.md` 文件，正文第一行必须是标题（`# 一句话概括`）；更新已有文件时在末尾追加 `> 最后更新: YYYY-MM-DD`（日期用 `get_current_date`）。此约定已写入 `system_prompt`，Agent 无需额外记忆。

## 7. 已知边界与设计取舍
*   **记忆索引靠约定维护**：`index.md` 只列顶层分区导航，不强制 Agent 每次写文件都更新（避免索引 mtime 抖动导致提示词缓存失效）。子 index（`resources/index.md` 等）由 Agent 按需维护。
*   **扁平化牺牲结构化 tool_calls 语义**：历史工具调用被转为纯文本，模型看不到原生 `tool_calls` 结构。换来的好处是彻底规避 DeepSeek 400 报错 + KV Cache 高命中，当前取舍值得。
*   **外部插件加载一次即缓存**：`mcp_install_plugin` 后需**重启应用**才能生效，工具列表不会热重载。
*   **前端审批状态依赖 Streamlit session**：多标签页/多用户共享同一 `MemorySaver`，`thread_id` 靠 `session_id` 隔离，单机使用无碍。