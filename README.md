# 🤖 AgentOS-Next: 极简微内核个人 AI Agent 操作系统

AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

项目彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。在 V4.4 版本中，我们完成了架构的终极跃迁，实现了**微内核、事件驱动、前后端分离**的现代化设计。

## 🛠️ 快速开始 (Quick Start)

### 方式一：本地一键部署（推荐开发者使用）
1. 克隆仓库：`git clone https://github.com/WYH-g-h/AgentOS-Next.git`
2. 进入项目目录：
   - **Windows**: 双击运行 `install.bat`
   - **Mac/Linux**: 终端运行 `chmod +x install.sh && ./install.sh`
3. 浏览器会自动打开 `http://localhost:8501` 即可体验。
*(注：需本地已安装 Python 3.12+)*

### 方式二：Docker 容器部署（推荐服务器或极致隔离使用）
1. 构建镜像：`docker build -t agent-os .`
2. 启动 UI（自动挂载本地工作区，防止记忆丢失）：
   ```
   # Windows (PowerShell)
   docker run -d -p 8501:8501 -v "${PWD}/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os
   
   # Mac/Linux
   docker run -d -p 8501:8501 -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os
   ```
3. 启动独立 API 服务：
   ```
   docker run -d -p 8080:8080 -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os python api_server.py
   ```
4. Windows 用户便捷操作：双击 `start.bat` 一键启动容器，双击 `stop.bat` 一键清理释放资源。

---

## ✨ V4.4 核心特性

1. **微内核架构 (Microkernel)**：通过 `registry.py` 实现依赖注入、服务发现与热插拔覆盖。核心引擎不硬编码任何具体实现。
2. **事件总线 (Event Hooks)**：引入 `@hook` 装饰器，将沙箱、审计、敏感词过滤等横切逻辑彻底剥离，支持中间件式的拦截与放行。
3. **企业级凭证隔离**：`EnvProvider` 统一接管，安全沙箱在 `before_tool` 钩子中自动注入 API Key，子进程和模型全程无感，杜绝泄露。
4. **全端引擎分离 (Pi Agent 风格)**：新增 `engine.py`，接管全部 LangGraph 调度与状态机流转。Streamlit UI 与 FastAPI 接口完全剥离，双端共用同一套业务引擎。
5. **文件即记忆 (File as State)**：抛弃向量库，采用 B+ 树 Markdown 结构（总索引 -> 子索引 -> 实体文件），依靠大模型的逻辑能力进行精准检索与持久化。
6. **离线可用**：内置离线 `tiktoken` 词典（`assets/`），在断网或无外网环境下完美运行，无惧网络波动。

## 📂 核心目录架构

```
AgentOS-Next/
├── assets/                      # 📦 离线资源（如 tiktoken 离线词典）
├── core/                        # 🧠 微内核与系统底座
│   ├── registry.py              # 绝对核心：服务注册、装饰器、通用扫描、并发锁
│   ├── logger.py                # 统一日志：带时间戳，隔离主/子进程输出
│   ├── mcp_engine/              # MCP 通信底座（子进程隔离）
│   └── native/                  # 🌟 原生纯逻辑组件（依赖注入）
│       ├── config.py            # 业务配置：Token预算、提示词配置
│       ├── workspace.py         # 资源底座：目录初始化、文件读写
│       ├── context_manager.py   # 上下文大管家：切片、扁平化
│       ├── prompt_provider.py   # 提示词服务：动态拼装记忆索引与技能
│       ├── memory_store.py      # 会话与轨迹存储
│       ├── skill_router.py      # 技能路由
│       ├── sandbox.py           # 🛡️ 安检规则底座
│       ├── env_provider.py      # 🔐 环境变量提供者
│       └── graph_builder.py     # 图构建器：LangGraph 拓扑封装
├── plugins/                     # 🔌 插件装配区（热插拔 + 事件挂载）
│   ├── native_plugins.py        # 原生服务注册
│   ├── native_hooks.py          # 原生钩子注册（沙箱拦截、凭证注入）
│   └── external_plugins/        # 第三方扩展（通过 override=True 覆盖）
├── mcp_servers/                 # 🛠️ 外部工具仓库（子进程隔离）
│   ├── native_tools.py          # 基础工具：fs_*, run_shell, python_execute 等
│   └── mcp_plugins.py           # 插件管理工具
├── skills/                      # 🛡️ 种子技能库（随工作区初始化自动播种）
├── workspace/                   # 🌟 Agent 唯一数据源（记忆/产出）
├── engine.py                    # 🚀 无状态引擎：封装 Agent 运行流（会话路由）
├── app.py                       # 💻 Streamlit 前端（纯 UI）
├── api_server.py                # 🌐 FastAPI 后端（SSE流式、审批接口）
├── Dockerfile                   # 🐳 容器化构建文件
├── .dockerignore                # 🐳 构建忽略清单
├── install.bat / install.sh     # ⚡ 本地一键安装脚本
├── start.bat / stop.bat         # ⚡ Docker 一键启停脚本
└── config.py                    # ⚙️ 全局物理路径配置
```

---

## 🧠 架构深度解析

### 1. 双轨制核心机制：服务与钩子
*   **服务（Service）**：静态的管子。通过 `@service("xxx")` 注册，代表系统的能力（如 LLM、记忆）。由主流程主动通过 `get()` 获取。
*   **钩子（Hook）**：动态的过滤节点。通过 `@hook("事件名")` 挂载。系统在生命周期（如 `before_tool`）触发时自动执行，支持返回字符串来阻断主流程。

### 2. 彻底的前后端分离与 API 化
*   **AgentEngine**：作为中间层，接管了图的构建、状态挂起验证（`approval`）、自动保存记忆。
*   **Streamlit (app.py)**：纯前端，调 `engine.chat_stream()` 和 `engine.resume()`，不碰底层。
*   **FastAPI (api_server.py)**：提供 `/chat`、`/chat/stream`（SSE）、`/resume` 工业级接口。若图触发安全拦截，后端返回 `status: interrupted` 及 `pending_tools`，前端直接渲染。

### 3. 极致的上下文与记忆清洗
*   **配置分离**：根目录 `config.py` 仅含路径；业务参数收敛至 `core/native/config.py`。
*   **PromptProvider 服务**：动态拼装系统提示词、记忆索引、技能目录，并支持按 Hash 缓存。
*   **防死循环与截断**：扁平化历史、`repeat_count` 打断重复调用、超长工具输出强制截断。

---

## ⚙️ 进阶配置

### 环境变量
你可以通过设置以下环境变量来定制你的 Agent：
*   `DEEPSEEK_API_KEY`: 必填，云端主脑认证。
*   `AGENT_WORKSPACE_DIR`: 选填，自定义工作区路径（默认是项目下的 `workspace`）。
*   `USE_CLOUD_MODEL`: 选填，设置为 `false` 时使用本地 Ollama 模型。
*   `GITHUB_TOKEN` / `WEATHER_API_KEY`: 选填，供沙箱在调用外部 API 时自动注入。

### 运行后端 API 模式
如果你只想把它作为一个纯后端服务，不需要 Streamlit 界面：

```
python api_server.py
# 访问 http://127.0.0.1:8080/docs 查看 Swagger 接口文档
```

---

## 🗺️ 下一步演进规划 (Roadmap to V5.0)
1.  **UI 模块化（微前端）**：参考后端微内核，将 `app.py` 拆解为独立 UI 组件（如聊天块、上传块、可视化块），通过注册表动态装配渲染，实现前端热插拔。
2.  **多前端接入**：基于剥离的 Engine 和 API，开发 Web 前端（Vue/React）或微信机器人。
3.  **梦境调度器**：后台定时任务，夜间自动反思 `daily_logs` 并折叠记忆。
4.  **子代理协作**：注册 `delegate_task` 工具，把长任务外包给本地 Ollama。
5.  **结构化记忆检索**：在记忆库文件数 > 100 时，引入基于标签的原语检索。

---

## 🤝 贡献与反馈
欢迎提交 Issue 或 Pull Request。如果你觉得这个项目有意思，请点一个 ⭐ Star！
