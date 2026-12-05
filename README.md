# 🤖 AgentOS-Next 项目全景状态报告 (V3.0 模块化解耦版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

项目彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，全面倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。通过全异步状态机和人类在环（Human-in-the-loop）审批，实现了极高透明度的自主规划、代码编写与自我进化能力。

**V3.0 核心进化**：
1. **工作区完全解耦**：通过环境变量挂载任意外部工作区，核心引擎与业务数据彻底分离，为打包独立 SDK 奠定基础。
2. **种子技能库保底**：将元技能（如 `skill_creator`）放在代码仓库只读区，防止工作区被重置后 Agent 丧失“造物”能力。
3. **执行器分流与拦截**：将“系统 CLI” (`run_shell`) 与“代码执行” (`python_execute`) 严格剥离，并加入代码级防越狱拦截。
4. **配置中心化**：引入 `MODE_CONFIG`，根据云端/本地动态分配 Token 预算、工具数量和上下文窗口。

## 2. 核心目录架构

AgentOS-Next/
├── core/
│   ├── mcp/                     # MCP 通信目录
│   │   ├── mcp_client.py        # 极简通信底座（同步管道，轻量级）
│   │   ├── mcp_host.py          # 工具调度中心：拉取本地工具 + 动态加载外部插件
│   │   └── mcp_server.py        # 本地工具服务端（自动扫描 mcp_servers/，含 kwargs 解包）
│   ├── context_manager.py       # 大管家：上下文切片、记忆注入、纯文本清洗
│   ├── memory_manager.py        # 记忆底座：初始化文件树、存读 chat_history 与 trace
│   └── skill_router.py          # 技能路由：扫描工作区技能库，注入技能元数据
├── mcp_servers/                 # 🌟 核心工具仓库（会被 mcp_server.py 自动注册）
│   ├── native_tools.py          # 文件与系统原语：fs_read/write/append, run_shell, python_execute
│   └── mcp_plugins.py           # 插件管理原语：mcp_list_plugins, mcp_install_plugin
├── skills/                      # 🛡️ 种子技能库（作为只读副本保底，防工作区重置）
│   └── skill_creator/           # “创造技能的技能”（元技能）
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
└── config.py                    # 全局路径、黑白名单、模型环境与 MODE_CONFIG 配置

## 3. 核心机制与实现状态 (V3.0)

### 3.1 深度上下文清洗与 KV Cache 优化
*   **Token 预算截断**：`context_manager.py` 按 `MODE_CONFIG` 动态分配历史预算（云端 12000，本地 3000），拒绝按“条数”粗暴截断。
*   **记忆动态注入**：每次请求前，自动将 `memory/index.md`（限制 1000 字符防爆）拼入 System Prompt，让 Agent 带着“地图”找资料，实现跨会话长期记忆。
*   **彻底扁平化工具历史**：将复杂的 `tool_calls` 与 `ToolMessage` 强行转化为纯文本对话，根除 DeepSeek 的 `400 报错`，且保证 KV Cache 高命中率。

### 3.2 双引擎与工具权限控制
*   **配置驱动**：通过 `config.py` 中的 `MODE_CONFIG`，一键切换云端/本地模型，并自动适配 `recursion_limit`（云端 60，本地 30）。
*   **执行器剥离**：
    *   `run_shell`：白名单仅限系统命令（剔除 python），负责拉起 git、npm 等进程。
    *   `python_execute`：专用于执行内联 Python 代码，内置 `__import__`、`os.system` 等高危关键字拦截，并严格限制在 `WORKSPACE_DIR` 内运行。
*   **完美的人类审批（图打断）**：`graph.py` 的 `should_continue` 引入了“防复读机”机制，并精准拦截 `run_shell`、`python_execute`、`mcp_install_plugin` 等重武器。

### 3.3 工作区解耦与可移植化
*   **环境变量接管**：核心引擎仅通过 `AGENT_WORKSPACE_DIR` 环境变量定位工作区。用户可以在任何地方、任何机器上挂载自己的项目目录。
*   **无缝打包**：为未来提取 `core/` 和 `graph.py` 作为独立 PyPI 包打下基础，让 AgentOS 能作为 SDK 嵌入任何 FastAPI 或桌面应用。

## 4. 当前高光时刻
1.  **惊为天人的自我进化**：让 Agent 自主写 Python 脚本（Playwright），自主发现超时问题，自主 `time.sleep(8)` 强等待，最终截出百度首页，并将经验写入 `lessons/`。
2.  **优雅的抗上下文截断**：在长线任务中，Agent 会自动把 `progress.md` 当做“外挂固态硬盘”，完成 10+ 步的复杂任务而不会“失忆”。
3.  **稳定的长线运行**：依靠 `tiktoken` 动态预算和全异步架构，彻底告别了本地模型爆显存、云端模型报 400 的问题。

## 5. 下一步演进规划 (Roadmap to V4.0)
1.  **子代理协作接入 (Sub-Agent)**：把本地 Ollama 封装成 `delegate_task_to_local` 工具，让云端主脑学会“外包”长文本编写任务，实现省钱与算力平衡。
2.  **种子技能同步机制**：实现 `skills/` 下的模板在系统启动时，自动覆盖或同步到 `workspace/memory/agent/skills/` 的逻辑。
3.  **梦境调度器 (Dream Scheduler)**：引入定时任务，每天凌晨让云端模型读取 `daily_logs`，在后台反思、提炼并覆写 `index.md`。
4.  **梦境记忆折叠**：随着 `lessons` 和 `daily_logs` 膨胀，未来需要写一个专用的“清理技能”，让 Agent 定期合并冲突文件，实现记忆的“新陈代谢”。
5.  **多模态支持**：接入 `llava` 等多模态模型，让 Agent 能直接“看懂”它自己截的图，从而验证 Playwright 脚本是否执行成功。

## 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11 (已验证), Linux/macOS (支持), Python 3.12
*   **核心依赖**：`pip install streamlit langgraph langchain-ollama langchain-openai nest-asyncio tiktoken`
*   **工作区配置**：
    *   默认工作区为 `./workspace/`
    *   解耦部署时，设置环境变量：`export AGENT_WORKSPACE_DIR="/path/to/your/project"`
*   **环境变量**：需配置 `DEEPSEEK_API_KEY`，切换本地执行 `USE_CLOUD_MODEL="false"`。
*   **启动命令**：`streamlit run app.py`
```
