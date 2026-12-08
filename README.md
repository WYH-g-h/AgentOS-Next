# 🤖 AgentOS-Next 项目全景状态报告 (V4.3 事件驱动微内核版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

在 V3.x 版本中，我们彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。
在 **V4.3 版本**中，我们完成了史诗级的**微内核架构重构**，并引入了彻底解耦的**事件驱动体系**：
1. **微内核（Microkernel）**：通过 `registry.py` 实现依赖注入、服务发现与热插拔覆盖。
2. **事件总线（Event Hooks）**：引入 `@hook` 装饰器，将沙箱、审计、敏感词过滤等横切逻辑从核心图引擎中彻底剥离，实现“管道 + 过滤节点”的纯粹架构。
3. **企业级凭证隔离**：由 `EnvProvider` 统一接管，安全沙箱在 `before_tool` 钩子中自动完成 API Key 的隐式注入。
4. **引擎与视图分离 (Pi Agent 风格)**：LangGraph 拓扑与 Streamlit UI 完全剥离，`AgentEngine` 接管全部调度，为多端接入（API/CLI）做好准备。

## 2. 核心目录架构 (微内核 + 事件驱动)

AgentOS-Next/
├── core/                        # 🧠 微内核与系统底座
│   ├── registry.py              # 绝对核心：服务注册、@service/@hook 装饰器、通用扫描、并发锁
│   ├── logger.py                # 统一日志：带时间戳、级别，隔离主/子进程输出
│   ├── engine.py                # 无状态引擎：封装 Agent 运行流（chat_stream / resume）
│   ├── mcp_engine/              # MCP 通信底座（子进程隔离）
│   │   ├── mcp_client.py        # 通信底座（环境变量清洗、超时恢复）
│   │   ├── mcp_host.py          # 工具调度中心（Pydantic 泛型适配）
│   │   └── mcp_server.py        # 本地工具服务端子进程
│   └── native/                  # 🌟 原生纯逻辑组件
│       ├── workspace.py         # 资源底座：目录初始化、文件读写
│       ├── context_manager.py   # 上下文大管家：切片、扁平化、KV Cache
│       ├── memory_store.py      # 会话与轨迹存储
│       ├── skill_router.py      # 技能路由
│       ├── sandbox.py           # 🛡️ 安检规则底座（被 Hook 调用）
│       ├── env_provider.py      # 🔐 环境变量提供者（被 Hook 调用）
│       └── graph_builder.py     # 图构建器：LangGraph 拓扑封装
├── plugins/                     # 🔌 插件装配区（热插拔 + 事件挂载）
│   ├── native_plugins/          # 原生装配包
│   │   ├── native_plugins.py    # 原生服务注册（依赖注入）
│   │   └── native_hooks.py      # 原生钩子注册（沙箱拦截、凭证注入）
│   └── external_plugins/        # 第三方扩展（通过 override=True 覆盖服务或钩子）
├── mcp_servers/                 # 🛠️ 外部工具仓库（子进程隔离）
│   ├── native_tools.py          # 基础工具：fs_*, run_shell, python_execute 等
│   └── mcp_plugins.py           # 插件管理工具
├── skills/                      # 🛡️ 种子技能库
├── workspace/                   # 🌟 Agent 唯一数据源
├── app.py                       # 💻 Streamlit 前端（纯 UI）
└── config.py                    # ⚙️ 全局配置与提示词

## 3. 架构深度解析 (V4.3)

### 3.1 双轨制核心机制：服务（Service）与钩子（Hook）
*   **服务（Service）—— 静态的管子**：通过 `@service("xxx")` 注册，代表系统的能力（如 LLM、记忆、工作区）。由主流程主动通过 `get()` 获取并使用（依赖注入）。
*   **钩子（Hook）—— 动态的过滤节点**：通过 `@hook("事件名")` 挂载。系统在特定生命周期（如 `before_tool`）触发时，钩子自动执行。支持通过返回拦截字符串来中断主流程。
*   **热插拔覆盖**：不管是服务还是钩子，外部插件均可在 `plugins/external_plugins/` 中通过设置 `override=True` 无缝顶替原生实现。

### 3.2 管道与过滤：图引擎的极致纯粹
*   **`graph_builder.py` 彻底解耦**：图引擎内部不再包含任何沙箱或安全判定逻辑。执行工具前，它只负责 `trigger_hook("before_tool")`；如果有人拦截，就阻断；没人拦截，就执行。
*   **前后置钩子接入**：
    *   `before_llm` / `after_llm`：用于动态上下文注入、回答过滤。
    *   `before_tool` / `after_tool`：用于沙箱拦截、凭证注入、结果脱敏。
    *   `on_tool_error`：用于异常捕获与告警。

### 3.3 DSH 风格安全沙箱与凭证隔离
*   **前置拦截**：原生沙箱挂载在 `before_tool` 钩子上。支持拦截 `run_shell` 管道符绕过、`python_execute` 动态反射、`call_api` 域名欺骗与路径穿越。
*   **凭证注入**：`EnvProvider` 在主进程扫描敏感 Token，仅当 `call_api` 通过校验时，由钩子自动修改 `args` 注入 Headers，子进程和模型全程无感。

### 3.4 上下文清洗与防死循环
*   **扁平化历史**：工具调用历史被转化为纯文本，规避 DeepSeek 400 报错。
*   **防复读与步数限制**：`repeat_count` 由图引擎计算并闭环，防止死循环；`steps > 15` 强制结束。
*   **长度截断**：工具输出超过 `tool_output_limit` 强制截断，防爆显存。

## 4. 当前高光时刻
1.  **管道与传感器的完美配合**：想加监控、审计、脱敏？写个 `@hook` 丢进 plugins，主流程代码纹丝不动。
2.  **自主进化**：Agent 自主写 Playwright 脚本截图百度首页，并将经验写入 `lessons/`。
3.  **抗上下文截断**：把 `progress.md` 当做外挂固态硬盘，完成 10+ 步复杂任务而不失忆。

## 5. 下一步演进规划 (Roadmap to V5.0)
1.  **API 化 (FastAPI)**：`AgentEngine` 已剥离，新增 `main.py` 暴露 `/chat`（SSE 流式）接口即可。
2.  **梦境调度器**：后台定时任务，夜间自动反思 `daily_logs` 并覆写 `index.md`。
3.  **子代理协作**：注册 `delegate_task` 工具，把长任务外包给本地 Ollama。
4.  **多端接入**：基于剥离的 Engine，开发 Web UI、桌面端或微信机器人。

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