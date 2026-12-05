# 🤖 AgentOS-Next 项目全景状态报告 (V3.1 安全扩展版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

项目彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，全面倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。通过全异步状态机和人类在环（Human-in-the-loop）审批，实现了极高透明度的自主规划、代码编写与自我进化能力。

**V3.1 核心进化**：
1. **通用 API 接入能力**：新增 `call_api` 兜底原语，允许 Agent 直接通过传入 RESTful 端点和参数调用任意外部服务，打破能力孤岛。
2. **企业级凭证注入隔离**：彻底抛弃 `.env` 明文文件，全面使用系统环境变量。在 MCP 子进程中实现“敏感变量清洗”，并在 `call_api` 底层实现域名的“凭证自动注入”，确保大模型全程接触不到明文密钥。
3. **种子技能自动同步**：新增 `_sync_seed_skills` 机制，在新工作区启动时，自动将只读区的元技能（如 `skill_creator`）播种到工作区，保障“造物能力”永不丢失。
4. **执行器分流与隔离**：将“系统 CLI” (`run_shell`) 与“代码执行” (`python_execute`) 严格剥离，并加入代码级防越狱关键字拦截。

## 2. 核心目录架构

AgentOS-Next/
├── core/
│   ├── mcp/                     # MCP 通信目录
│   │   ├── mcp_client.py        # 极简通信底座（含敏感环境变量清洗）
│   │   ├── mcp_host.py          # 工具调度中心：拉取本地工具 + 动态加载外部插件
│   │   └── mcp_server.py        # 本地工具服务端（自动扫描 mcp_servers/，含 kwargs 解包）
│   ├── context_manager.py       # 大管家：上下文切片、记忆注入、纯文本清洗
│   ├── memory_manager.py        # 记忆底座：初始化文件树、同步种子技能、存读历史
│   └── skill_router.py          # 技能路由：扫描工作区技能库，注入技能元数据
├── mcp_servers/                 # 🌟 核心工具仓库（会被 mcp_server.py 自动注册）
│   ├── native_tools.py          # 文件/系统/API原语：fs_*, run_shell, python_execute, call_api，ask_user，finish_task，get_current_date
│   └── mcp_plugins.py           # 插件管理原语：mcp_list_plugins, mcp_install_plugin
├── skills/                      # 🛡️ 种子技能库（作为只读副本保底）
│   └── skill_creator/           # “创造技能的技能”（每次新工作区自动同步）
├── workspace/                   # 🌟 Agent 的唯一数据源（可通过环境变量 AGENT_WORKSPACE_DIR 自定义）
│   ├── mcp_registry.json        # 动态 MCP 插件注册表
│   └── memory/                  # 🧠 B+ 树记忆库
│       ├── index.md             # 全局记忆库总索引（每次对话动态注入 System Prompt）
│       ├── sessions/            # 各会话的纯文本聊天记录
│       ├── traces/              # 全量轨迹（给开发者 Debug 用）
│       ├── user/                # 用户画像与偏好
│       ├── agent/               
│       │   ├── skills/          # 运行时技能库（渐进式披露）
│       │   ├── lessons/         # 踩坑经验库
│       │   └── memories/        # 长期事实与长任务进度 (progress.md)
│       ├── resources/           # 外部资料库
│       └── daily_logs/          # 每日事件日志
├── graph.py                     # LangGraph 主图拓扑（全异步 async def）
├── app.py                       # Streamlit 前端 UI（支持异步流和审批拦截）
└── config.py                    # 全局路径、黑白名单、模型环境、API凭证映射与 MODE_CONFIG


## 3. 核心机制与实现状态 (V3.1)

### 3.1 深度上下文清洗与 KV Cache 优化
*   **Token 预算截断**：`context_manager.py` 按 `MODE_CONFIG` 动态分配历史预算（云端 12000，本地 3000），拒绝按“条数”粗暴截断。
*   **记忆动态注入**：每次请求前，自动将 `memory/index.md`（限制 1000 字符防爆）拼入 System Prompt，让 Agent 带着“地图”找资料，实现跨会话长期记忆。
*   **彻底扁平化工具历史**：将复杂的 `tool_calls` 与 `ToolMessage` 强行转化为纯文本对话，根除 DeepSeek 的 `400 报错`，且保证 KV Cache 高命中率。

### 3.2 深度安全沙箱与凭证隔离
*   **执行器剥离与拦截**：`run_shell` 白名单仅限系统命令（剔除 python）；`python_execute` 专用于执行内联 Python，内置高危代码拦截。
*   **凭证隐式注入**：`call_api` 支持调用任意外部 API。密钥全部由系统环境变量注入，底层自动匹配域名并追加 `Authorization` 请求头，模型无法窥探。
*   **子进程环境清洗**：启动 `mcp_server` 时，动态剔除环境变量中的敏感密钥（如 `GITHUB_TOKEN`, `DEEPSEEK_API_KEY`），防止 Agent 使用 `run_shell` 窃取。
*   **完美的人类审批（图打断）**：`should_continue` 引入了“防复读机”机制，并精准拦截 `run_shell`、`python_execute`、`mcp_install_plugin` 以及 `call_api` 等重武器。

### 3.3 工作区解耦与开箱即用
*   **环境变量接管**：核心引擎仅通过 `AGENT_WORKSPACE_DIR` 环境变量定位工作区，支持任意位置挂载。
*   **种子技能自动落盘**：`MemoryManager` 初始化时，自动将项目仓库 `skills/` 目录下的只读元技能通过 `shutil.copytree` 同步到工作区，实现随插随用。

## 4. 当前高光时刻
1.  **惊为天人的自我进化**：让 Agent 自主写 Python 脚本（Playwright），自主发现超时问题，自主 `time.sleep(8)` 强等待，最终截出百度首页，并将经验写入 `lessons/`。
2.  **优雅的抗上下文截断**：在长线任务中，Agent 会自动把 `progress.md` 当做“外挂固态硬盘”，完成 10+ 步的复杂任务而不会“失忆”。
3.  **稳定的长线运行**：依靠 `tiktoken` 动态预算和全异步架构，彻底告别了本地模型爆显存、云端模型报 400 的问题。

## 5. 下一步演进规划 (Roadmap to V4.0)
1.  **子代理协作接入 (Sub-Agent)**：把本地 Ollama 封装成 `delegate_task_to_local` 工具，让云端主脑学会“外包”长文本编写任务，实现省钱与算力平衡。
2.  **梦境调度器 (Dream Scheduler)**：引入定时任务，每天凌晨让云端模型读取 `daily_logs`，在后台反思、提炼并覆写 `index.md`。
3.  **梦境记忆折叠**：随着 `lessons` 和 `daily_logs` 膨胀，未来需要写一个专用的“清理技能”，让 Agent 定期合并冲突文件，实现记忆的“新陈代谢”。
4.  **多模态支持**：接入 `llava` 等多模态模型，或利用 DeepSeek 原生文件 API，让 Agent 能直接“看懂”它自己截的图，验证脚本执行结果。

## 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11 (已验证), Linux/macOS (支持), Python 3.12
*   **核心依赖**：`pip install streamlit langgraph langchain-ollama langchain-openai nest-asyncio tiktoken`
*   **工作区配置**：
    *   默认工作区为 `./workspace/`
    *   解耦部署时，设置环境变量：`export AGENT_WORKSPACE_DIR="/path/to/your/project"`
*   **环境变量（安全注入）**：
    *   `DEEPSEEK_API_KEY`：云端主脑认证
    *   `GITHUB_TOKEN` 等：供 `call_api` 自动注入的第三方凭证
    *   切换本地模型：`export USE_CLOUD_MODEL="false"`
*   **启动命令**：`streamlit run app.py`