# 🤖 AgentOS-Next 项目全景状态报告 (V4.2 安全微内核版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

在 V3.x 版本中，我们彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。
在 **V4.x 版本**中，我们完成了史诗级的**微内核架构重构**与**安全加固**：
1. **引入微内核（Microkernel）**：通过 `registry.py` 实现依赖注入、服务发现与插件覆盖（Override）机制，核心引擎不再硬编码任何具体实现。
2. **DSH 风格沙箱**：将安全检查从工具中彻底剥离，通过 `system.sandbox` 服务实现统一的“事前拦截 + 事后格式化”。
3. **企业级凭证隔离**：引入 `EnvProvider`，实现 API Key 的主进程沙箱注入，彻底防窃取。
4. **引擎与视图分离 (Pi Agent 风格)**：将 LangGraph 流转与 Streamlit UI 剥离，`app.py` 退化为纯渲染外壳，`AgentEngine` 接管全部调度。

## 2. 核心目录架构 (微内核 + 插件化)

AgentOS-Next/
├── core/                        # 🧠 微内核与系统底座
│   ├── registry.py              # 绝对核心：服务注册、@service/@tool 装饰器、通用扫描
│   ├── logger.py                # 统一日志：带时间戳、级别，隔离主/子进程输出
│   ├── engine.py                # 无状态引擎：封装 Agent 运行流（chat_stream / resume）
│   ├── mcp_engine/              # MCP 通信底座（子进程隔离）
│   │   ├── mcp_client.py        # 通信底座（环境变量清洗、超时恢复）
│   │   ├── mcp_host.py          # 工具调度中心（Pydantic 泛型适配）
│   │   └── mcp_server.py        # 本地工具服务端子进程
│   └── native/                  # 🌟 原生纯逻辑组件（依赖注入）
│       ├── workspace.py         # 资源底座：目录初始化、文件读写
│       ├── context_manager.py   # 上下文大管家：切片、扁平化、KV Cache
│       ├── memory_store.py      # 会话与轨迹存储
│       ├── skill_router.py      # 技能路由
│       ├── sandbox.py           # 🛡️ 核心安全沙箱：拦截判定与凭证注入
│       ├── env_provider.py      # 🔐 环境变量提供者
│       └── graph_builder.py     # 图构建器：LangGraph 拓扑封装
├── plugins/                     # 🔌 插件装配区（热插拔）
│   ├── native_plugins.py        # 原生组件装配（含 override 机制）
│   └── external_plugins/        # 第三方扩展（允许覆盖原生服务）
├── mcp_servers/                 # 🛠️ 外部工具仓库（子进程隔离）
│   ├── native_tools.py          # 基础工具：fs_*, run_shell, python_execute 等
│   └── mcp_plugins.py           # 插件管理工具
├── skills/                      # 🛡️ 种子技能库
├── workspace/                   # 🌟 Agent 唯一数据源
├── app.py                       # 💻 Streamlit 前端（纯 UI）
└── config.py                    # ⚙️ 全局配置与提示词

## 3. 微内核与安全机制深度解析 (V4.2)

### 3.1 DSH 风格沙箱与凭证隔离
*   **前置拦截**：所有工具在执行前必须通过 `sandbox.confine()`。支持拦截 `run_shell` 管道符/重定向绕过（`&&`, `|`）、`python_execute` 动态反射、`call_api` 域名欺骗（`@` 绕过）与路径穿越。
*   **后置格式化**：执行结果由 `sandbox.format_output()` 统一包装，模型永远看到标准化的输出。
*   **凭证注入**：`EnvProvider` 在主进程扫描敏感 Token，仅当 `call_api` 通过域名校验时，由沙箱自动注入 Headers，子进程和模型全程无感。

### 3.2 上下文清洗与性能优化
*   **扁平化历史**：工具调用历史被转化为纯文本，规避 DeepSeek 400 报错。
*   **多模态防御**：`_count_tokens` 支持多模态 list 结构计算，防御空指针。
*   **防复读与步数限制**：`repeat_count` 防止死循环（允许重试一次），`steps > 15` 强制结束。

### 3.3 服务覆盖与并发安全
*   **热插拔覆盖**：通过 `@service("xxx", override=True)` 即可让外部插件无缝替换原生组件。
*   **并发初始化锁**：微内核 `get()` 引入 `threading.Lock`，确保多线程环境下单例初始化安全。

## 4. 当前高光时刻
1.  **极致的解耦体验**：换“记忆算法”或“沙箱规则”，只需在 `plugins/external_plugins/` 注册同名服务覆盖，核心代码纹丝不动。
2.  **自主进化**：Agent 自主写 Playwright 脚本截图百度首页，并将经验写入 `lessons/`。
3.  **抗上下文截断**：把 `progress.md` 当做外挂固态硬盘，完成 10+ 步复杂任务而不失忆。

## 5. 下一步演进规划 (Roadmap to V5.0)
1.  **API 化 (FastAPI)**：`AgentEngine` 已剥离，新增 `main.py` 暴露 `/chat`（SSE 流式）接口即可。
2.  **梦境调度器**：后台定时任务，夜间自动反思 `daily_logs` 并覆写 `index.md`。
3.  **子代理协作**：注册 `delegate_task` 工具，把长任务外包给本地 Ollama。
4.  **结构化检索**：记忆文件数 > 100 时，引入 `memory_search` 按标签打分检索。

## 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11 (已验证), Linux/macOS (支持), Python 3.12
*   **核心依赖**：`pip install streamlit langgraph langchain-ollama langchain-openai langchain-mcp-adapters nest-asyncio tiktoken pyyaml pydantic`
*   **启动命令**：`streamlit run app.py`
*   **环境变量**：
    *   `DEEPSEEK_API_KEY`：云端主脑认证
    *   `AGENT_WORKSPACE_DIR`：自定义工作区路径
    *   `USE_CLOUD_MODEL`：`false` 时使用本地 Ollama
    *   `GITHUB_TOKEN` / `WEATHER_API_KEY`：供沙箱自动注入

## 7. 已知边界与设计取舍
*   **工具体系双轨制**：`mcp_servers/` 运行在子进程；`plugins/` 运行在主进程。
*   **审批恢复校验**：恢复审批时校验图状态，防止恶意重放。若挂起状态被破坏，直接拒绝。