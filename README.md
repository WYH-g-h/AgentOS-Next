# 🤖 AgentOS-Next 项目全景状态报告 (V4.4 全端微内核版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

在 V3.x 版本中，我们彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。
在 **V4.4 版本**中，我们完成了架构的终极跃迁：
1. **微内核架构（Microkernel）**：通过 `registry.py` 实现依赖注入、服务发现与热插拔覆盖。
2. **事件总线（Event Hooks）**：引入 `@hook` 装饰器，将沙箱、审计、敏感词过滤等横切逻辑彻底剥离。
3. **企业级凭证隔离**：`EnvProvider` 统一接管，安全沙箱在 `before_tool` 钩子中自动注入 API Key，主/子进程物理隔离。
4. **全端引擎分离 (Pi Agent 风格)**：新增 `engine.py`，接管全部 LangGraph 调度与状态机流转。Streamlit UI 与 FastAPI 接口完全剥离，双端共用同一套业务引擎。

## 2. 核心目录架构 (微内核 + 事件驱动 + 双端)

AgentOS-Next/
├── core/                        # 🧠 微内核与系统底座
│   ├── registry.py              # 绝对核心：服务注册、装饰器、通用扫描、并发锁
│   ├── logger.py                # 统一日志：带时间戳，隔离主/子进程输出
│   ├── mcp_engine/              # MCP 通信底座（子进程隔离）
│   │   ├── mcp_client.py        # 通信底座（环境变量清洗、超时恢复）
│   │   ├── mcp_host.py          # 工具调度中心（Pydantic 泛型适配）
│   │   └── mcp_server.py        # 本地工具服务端子进程
│   └── native/                  # 🌟 原生纯逻辑组件
│       ├── config.py            # 业务配置：Token预算、提示词配置
│       ├── workspace.py         # 资源底座：目录初始化、文件读写
│       ├── context_manager.py   # 上下文大管家：切片、扁平化
│       ├── prompt_provider.py   # 提示词服务：动态拼装记忆索引与技能
│       ├── memory_store.py      # 会话与轨迹存储
│       ├── skill_router.py      # 技能路由
│       ├── sandbox.py           # 🛡️ 安检规则底座（被 Hook 调用）
│       ├── env_provider.py      # 🔐 环境变量提供者
│       └── graph_builder.py     # 图构建器：LangGraph 拓扑封装
├── plugins/                     # 🔌 插件装配区（热插拔 + 事件挂载）
│   ├── native_plugins.py        # 原生服务注册（依赖注入）
│   ├── native_hooks.py          # 原生钩子注册（沙箱拦截、凭证注入）
│   └── external_plugins/        # 第三方扩展（通过 override=True 覆盖）
├── mcp_servers/                 # 🛠️ 外部工具仓库（子进程隔离）
│   ├── native_tools.py          # 基础工具：fs_*, run_shell, python_execute 等
│   └── mcp_plugins.py           # 插件管理工具
├── skills/                      # 🛡️ 种子技能库
├── workspace/                   # 🌟 Agent 唯一数据源（记忆/产出）
├── engine.py                    # 🚀 无状态引擎：封装 Agent 运行流（会话路由）
├── app.py                       # 💻 Streamlit 前端（纯 UI）
├── api_server.py                # 🌐 FastAPI 后端（SSE流式、审批接口）
└── config.py                    # ⚙️ 全局物理路径配置

## 3. 架构深度解析 (V4.4)

### 3.1 双轨制核心机制：服务与钩子
*   **服务（Service）—— 静态的管子**：通过 `@service("xxx")` 注册，代表系统的能力（如 LLM、记忆、工作区）。由主流程主动通过 `get()` 获取。
*   **钩子（Hook）—— 动态的过滤节点**：通过 `@hook("事件名")` 挂载。系统在生命周期（如 `before_tool`）触发时，自动执行，支持拦截并阻断主流程。

### 3.2 彻底的前后端分离与 API 化
*   **AgentEngine**：作为中间层，接管了图的构建、状态挂起验证（`approval`）、自动保存记忆等脏活累活。
*   **Streamlit (app.py)**：纯前端，调 `engine.chat_stream()` 和 `engine.resume()`，不碰底层。
*   **FastAPI (api_server.py)**：提供 `/chat`、`/chat/stream`（SSE）、`/resume` 工业级接口。
*   **审批状态统一下发**：后端校验图状态，如果挂起，返回 `status: interrupted` 及 `pending_tools`，前端直接渲染，彻底解耦。

### 3.3 极致的上下文与记忆清洗
*   **配置分离**：根目录 `config.py` 仅含路径；业务参数收敛至 `core/native/config.py`。
*   **PromptProvider 服务**：动态拼装系统提示词、记忆索引、技能目录，并支持按 Hash 缓存。
*   **防死循环与截断**：扁平化历史、`repeat_count` 打断重复调用、超长工具输出强制截断。

## 4. 当前高光时刻
1.  **高度自主进化**：在一次复杂任务中，Agent 自主 `dir /s /b` 扫描全盘、读取各级索引、修正错误的技能登记、并自动生成用户画像（`profile.md`）与长期事实记忆。
2.  **API 闭环**：FastAPI 端完美实现 SSE 流式对话、高危操作挂起、同意/拒绝审批闭环。

## 5. 下一步演进规划 (Roadmap to V5.0)
1.  **多前端接入**：基于剥离的 Engine 和 API，开发 Web 前端（Vue/React）或微信机器人。
2.  **梦境调度器**：后台定时任务，夜间自动反思 `daily_logs` 并折叠记忆。
3.  **子代理协作**：注册 `delegate_task` 工具，把长任务外包给本地 Ollama。
4.  **向量混合检索**：在记忆库文件数 > 100 时，引入结构化检索原语。

## 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11 (已验证), Linux/macOS (支持), Python 3.12
*   **核心依赖**：`pip install streamlit fastapi uvicorn sse-starlette langgraph langchain-ollama langchain-openai langchain-mcp-adapters nest-asyncio tiktoken pyyaml pydantic`
*   **启动命令**：
    *   前端 UI：`streamlit run app.py`
    *   后端 API：`python api_server.py`
*   **环境变量**：
    *   `DEEPSEEK_API_KEY`：云端主脑认证
    *   `AGENT_WORKSPACE_DIR`：自定义工作区路径
    *   `USE_CLOUD_MODEL`：`false` 时使用本地 Ollama

## 7. 快速开始 (Quick Start)
## 🛠️ 快速开始 (Quick Start)

### 方式一：本地一键部署（推荐开发者使用）
1. 克隆仓库：`git clone https://github.com/WYH-g-h/AgentOS-Next.git`
2. 进入目录：
   - **Windows**: 双击运行 `install.bat`
   - **Mac/Linux**: 终端运行 `chmod +x install.sh && ./install.sh`
3. 浏览器会自动打开 `http://localhost:8501` 即可体验。
*(注：需本地已安装 Python 3.12+)*

### 方式二：Docker 容器部署（推荐服务器使用）
1. 确保已安装 Docker 和 Docker Compose。
2. 构建镜像：`docker build -t agent-os .`
3. 启动 UI：
   ```bash
   docker run -d -p 8501:8501 -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os