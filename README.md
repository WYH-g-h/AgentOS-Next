# 🤖 AgentOS-Next 项目全景状态报告 (V4.0 微内核架构版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

在 V3.x 版本中，我们彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。
而在 **V4.0 版本**中，我们进行了史诗级的**架构重构**：
1. **引入微内核（Microkernel）**：通过 `registry.py` 实现依赖注入与服务发现，核心引擎不再硬编码任何具体实现。
2. **资源层深度抽象**：隔离文件系统，所有业务逻辑只面向 `Workspace` 接口编程，未来可无缝切换云存储/SQLite。
3. **引擎与视图分离 (Pi Agent 风格)**：将 LangGraph 的流转与 Streamlit UI 彻底剥离，`app.py` 退化为纯渲染外壳，`AgentEngine` 接管全部业务调度。

## 2. 核心目录架构 (微内核 + 插件化)

AgentOS-Next/
├── core/                        # 🧠 微内核与系统底座
│   ├── registry.py              # 绝对核心：服务注册表、@service 装饰器、@tool 装饰器、通用扫描器
│   ├── engine.py                # 无状态引擎：封装 Agent 运行流，屏蔽底层图细节
│   ├── mcp_engine/              # MCP 通信底座
│   │   ├── mcp_client.py        # 极简通信底座（含敏感环境变量清洗、超时自恢复）
│   │   ├── mcp_host.py          # 工具调度中心（适配 MCP Server 返回格式）
│   │   └── mcp_server.py        # 本地工具服务端子进程（自动扫描 mcp_servers/）
│   └── native/                  # 🌟 原生纯逻辑组件（全部依赖注入，无外部硬编码）
│       ├── workspace.py         # 资源底座：接管目录初始化、文件读写、技能扫描
│       ├── context_manager.py   # 上下文大管家：切片、扁平化、KV Cache 缓存优化
│       ├── memory_store.py      # 会话与轨迹存储：只做数据的存与读
│       ├── skill_router.py      # 技能路由：拼装技能 Prompt
│       └── graph_builder.py     # 图构建器：将 LangGraph 的节点与路由拓扑封装成纯函数
├── plugins/                     # 🔌 插件装配区（热插拔）
│   ├── native_plugins.py        # 原生组件组装：将 core/native 里的类实例化并挂载
│   └── external_plugins/        # 第三方扩展（如自定义记忆库、新的 LLM 供应商）
├── mcp_servers/                 # 🛠️ 外部工具仓库（给 Agent 用的手脚）
│   ├── native_tools.py          # 基础工具：fs_*, run_shell, python_execute, call_api 等
│   └── mcp_plugins.py           # 插件管理工具：动态安装 MCP 外部插件
├── skills/                      # 🛡️ 种子技能库（只读副本，新工作区自动播种）
├── workspace/                   # 🌟 Agent 的唯一数据源（可通过 AGENT_WORKSPACE_DIR 自定义）
│   ├── memory/                  # 🧠 文件即记忆 (B+ 树结构索引)
│   └── outputs/                 # 产出区（所有代码、截图必须落这里）
├── app.py                       # 💻 Streamlit 前端（纯 UI，调 engine 与 registry）
└── config.py                    # ⚙️ 全局配置、提示词、黑白名单、危险工具清单

## 3. 微内核架构深度解析 (V4.0)

### 3.1 控制反转 (IoC) 与服务键发现
*   **彻底解耦**：`graph_builder.py` 不再 `import` 具体的 `ChatOpenAI` 或 `MemoryStore`，而是通过 `get("llm.base")`、`get("memory.store")` 向微内核索要。
*   **即插即用**：在 `plugins/native_plugins.py` 中，通过 `@service("xxx")` 将原生组件、外部模型一键绑定。外部插件只要放在 `plugins/external_plugins/` 下，后加载的同名服务会自动覆盖原生服务，实现无痛热替换。
*   **统一扫描引擎**：`scan_and_load()` 同时服务于主进程（扫 `plugins` 拿服务）与子进程（扫 `mcp_servers` 拿工具），一套代码，双重用途。

### 3.2 深度上下文清洗与 KV Cache 优化
*   **彻底扁平化工具历史**：将复杂的 `tool_calls` 与 `ToolMessage` 强行转化为纯文本对话，根除 DeepSeek 的 `400 报错`。
*   **孤儿清洗**：`_drop_orphan_tool_results` 丢弃“只有执行结果、没有调用工具”的孤立 AIMessage。
*   **多模态防御**：`_count_tokens` 支持处理 `list` 结构的多模态 content，且防 `None` 崩溃。

### 3.3 深度安全沙箱与凭证隔离
*   **执行器剥离**：`run_shell` 白名单剔除 python；`python_execute` 内置高危代码拦截。
*   **凭证隐式注入**：`call_api` 底层自动按域名追加环境变量中的密钥，模型全程无法窥探。
*   **子进程环境清洗**：启动 `mcp_server` 时剔除敏感 Key，防越狱窃取。
*   **人类审批**：`should_continue` 精准拦截危险工具，UI 层利用 `interrupt` 挂起图，等待前端审批。

### 3.4 防死循环与稳健性
*   **步数硬限制**：`steps > 15` 强制 end。
*   **防复读机**：`repeat_count` 基于最近两次工具调用是否相同计算。首次重复放行（允许重试），第二次重复强制 end。
*   **并发工具上限**：单轮工具超限会被强制替换为系统拦截提示。

## 4. 当前高光时刻
1.  **极致的解耦体验**：在 V4.0 中，如果你想换一个更聪明的“记忆合并算法”，你不需要动 `graph.py` 或 `app.py`，只需要在 `plugins/external_plugins/` 里写个新类，用 `@service("memory.store")` 覆盖掉，重启即生效。
2.  **自我进化**：Agent 自主写 Playwright 脚本截图百度首页，并将经验写入 `lessons/`。
3.  **抗上下文截断**：长线任务中，Agent 把 `progress.md` 当做“外挂硬盘”，完成 10+ 步复杂任务而不失忆。

## 5. 下一步演进规划 (Roadmap to V4.5)
1.  **API 化 (FastAPI)**：因为 `AgentEngine` 已经剥离了 UI，现在只需要花半小时，加一个 `main.py` 提供 `/chat` 接口（使用 SSE 流式推送），即可拥有独立的后端服务。
2.  **梦境调度器 (Dream Scheduler)**：引入后台定时任务，每天凌晨让云端模型读取 `daily_logs`，在后台反思、提炼并覆写 `index.md`。
3.  **子代理协作 (Sub-Agent)**：在 `plugins` 里注册一个新的 `delegate_task` 工具，让云端主脑把耗时的长文本任务“外包”给本地 Ollama。
4.  **结构化记忆检索**：当文件数 > 100 时，引入 `memory_search` 原语，解析文件头部的标签进行打分检索。

## 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11 (已验证), Linux/macOS (支持), Python 3.12
*   **核心依赖**：`pip install streamlit langgraph langchain-ollama langchain-openai langchain-mcp-adapters nest-asyncio tiktoken pyyaml pydantic`
*   **启动命令**：`streamlit run app.py`
*   **环境变量**：
    *   `DEEPSEEK_API_KEY`：云端主脑认证
    *   `AGENT_WORKSPACE_DIR`：自定义工作区路径
    *   `USE_CLOUD_MODEL`：`false` 时使用本地 Ollama

## 7. 已知边界与设计取舍
*   **工具体系双轨制**：`mcp_servers/` 跑在子进程中隔离运行；`plugins/` 跑在主进程中做系统级装配。两者不可混淆。
*   **扁平化牺牲语义**：历史工具调用转为纯文本，牺牲了原生 `tool_calls` 结构，换来 KV Cache 高命中与零 400 报错。
*   **单机无锁运行**：`MemorySaver` 和 `registry` 目前是进程内单例，依赖 Streamlit 的 `session_id` 隔离，多用户需自行引入分布式改造。