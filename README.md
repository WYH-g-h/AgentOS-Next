```markdown
# 🤖 AgentOS-Next: 极简微内核个人 AI Agent 操作系统

AgentOS-Next 是一个基于 **LangGraph + MCP (Model Context Protocol) + 多模型路由** 构建的个人 AI Agent 操作系统。

项目抛弃“向量库 + 后台小模型提炼”的臃肿架构，坚持 **“极简原语 + 文件即记忆 (File as State)”** 哲学：微内核做服务/钩子/工具发现，原生 tool 序列驱动图执行，沙箱兜底安全，记忆与策略全部落成可编辑文件并热刷新；**运行时状态（会话/轨迹/统计）落 SQLite**，与模型可读写的 `memory/` 严格隔离。
```
---

## 🛠️ 快速开始 (Quick Start)

### 方式一：本地一键部署（推荐开发者使用）
1. 克隆仓库：`git clone https://github.com/WYH-g-h/AgentOS-Next.git`
2. 进入项目 `script` 目录：
   - **Windows**: 双击运行 `install.bat`
   - **Mac/Linux**: 终端运行 `chmod +x install.sh && ./install.sh`
3. 浏览器会自动打开 `http://localhost:8501` 即可体验。
*(注：需本地已安装 Python 3.12+，并配置 `DEEPSEEK_API_KEY`)*

### 方式二：Docker 容器部署
1. 构建镜像：`docker build -t agent-os .`
2. 启动 UI（挂载本地工作区，记忆持久化）：
   ```bash
   # Windows (PowerShell)
   docker run -d -p 8501:8501 -v "${PWD}/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os
   ```
   ```bash
   # Mac/Linux
   docker run -d -p 8501:8501 -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os
   ```
3. 启动独立 API 服务：
   ```bash
   docker run -d -p 8080:8080 -w /app -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os python api_server.py
   ```
4. Windows 便捷操作：`script/start.bat` 一键启动，`script/stop.bat` 一键清理。

### 方式三：命令行 CLI（纯后端，不依赖 Streamlit）
```bash
python cli.py "你好"                  # 一次性对话
python cli.py                         # 交互式 REPL（首次提问才创建会话）
python cli.py --session <id> "..."    # 指定会话续聊
```

---

## ✨ 核心特性

1. **后端微内核 (Backend Microkernel)**：`core/registry.py` 提供 `@service` / `@hook` / `@tool` 装饰器 + `scan_and_load` 扫描，依赖注入、懒加载单例、幂等扫描。全局状态挂 `sys.modules["core._registry_state"]` 单例，防 Streamlit 下模块双份导致服务未注册。
2. **服务键契约层 (Definitions)**：`core/definitions/` 定义 10 个 `@runtime_checkable` Protocol（`llm_provider`/`sandbox`/`workspace`/`memory_store`/`tokenizer`/`tool_provider`/`mcp_client`/`prompt_provider`/`skill_router`/`env_provider`）。Consumer 侧按 Protocol 标注类型 + `get(key, expect=Protocol)` 运行时 `isinstance` 校验（不满足 log warning），Provider 侧继承对应 Protocol。
3. **原生实现插件化**：原生实现类（`LocalFileWorkspace`/`LocalSandbox`/`MemoryStore`/`RuntimeDB`/`Tokenizer`/`EnvProvider`/`PromptProvider`/`SkillRouter`/`LLMProvider`）放在 `plugins/native_plugins/native/`，通过 `@service` 注册；`plugins/external_plugins/` 可 `override=True` 覆盖任意服务。核心 `core/` 只剩框架机制（`registry`/`engine`/`events`/`bootstrap`/`mcp_engine`/`native/{paths,config,context_manager,graph_builder}`）。
4. **事件钩子 (Event Hooks)**：`@hook` 挂载生命周期钩子（`before_llm`/`after_llm`/`before_tool`/`after_tool`/`on_tool_error`）。拦截型（`collect=False`，遇非 None 短路）+ 通知型（`collect=True`，跑完所有）；`before_tool` 支持 `fail_closed=True`（钩子异常拒绝放行，安全兜底）。核心钩子在 `native_hookes.py`（沙箱 + 凭证注入），外部 MCP 适配钩子在 `external_plugins/external_hooks.py`（Blender cwd 注入 / 外部工具路径改写）。
5. **统一启动 + 三入口**：`core/bootstrap.py` 的 `bootstrap()` 统一 `scan_and_load` + `workspace.init_environment()` + 构造 `AgentEngine`；`app.py`（Streamlit）、`api_server.py`（FastAPI，`lifespan` 阶段 bootstrap，`--reload` 不双启）、`cli.py`（CLI，交互式懒创建会话）共用。`paths.py` 已预留 `sys.frozen`（PyInstaller `_MEIPASS` + exe 同级 `workspace`）。
6. **多模型路由 (LLMProvider)**：`core/native/llm_models.py` 注册表（内置 + `config/models.json` 覆盖）+ `plugins/native_plugins/native/llm_provider.py` 的 `LLMProvider`（按模型名构造 `ChatOpenAI`/`ChatOllama` 实例；**每次新建不缓存**，避免 httpx AsyncClient 绑定旧 event loop 导致 `Event loop is closed`）。`AGENT_MODEL` 环境变量指定默认模型；`graph_builder.agent_node` 每次 `get("llm.provider").get()` 取当前默认（非单例冻结）。
7. **原生 tool 序列（云端）+ 闭合校验**：云端直发原生 `AIMessage(tool_calls)` + `ToolMessage`，不折叠成文本（避免模型复读）；`_select_native` 按原子块截断（`AIMessage(tool_calls)` + 紧随 `ToolMessage` 整块保留/丢弃），`_block_is_valid` 闭合校验防 API 400。`save_session_history` 按 `(user, assistant)` 轮次成对裁剪，且**只保留最终回答**（无 `tool_calls` 的 `AIMessage` 或 `finish_task` 的 summary），不把中间过程文本写进会话历史。
8. **沙箱兜底（无审批）**：
   - `run_shell`：黑名单正则 + 命令白名单 + 子命令黑名单（`git push/reset/clean/rebase/checkout`、`npm publish`、`pip uninstall`、`curl -X/-d`）+ **重定向输出到工作区外禁止**；后台进程记录句柄，MCP Server 退出（EOF）时清理；**输出过滤 `.runtime` 行**，不让模型看到内部运行时目录。
   - `python_execute`：**AST 检查**（禁止模块导入 `subprocess`/`ctypes`/`importlib`/`multiprocessing`/`shutil`/`socket`/`urllib`/`requests` 等；禁止调用 `eval`/`exec`/`getattr`/`os.system`/`os.walk`/`shutil.rmtree`/`Path.unlink` 等；禁止 `__builtins__` 访问与 `.unlink`/`.rmdir` 属性）+ **`open()` 放宽动态路径，由沙箱在放行时注入运行时 `open` 包装校验**（必须在 workspace 内、禁 `.runtime`）；字符串字面量越界仍 AST 静态拦。
   - `call_api`：仅 GET + 内网域名禁令 + 域名白名单 + **默认 SSL 证书校验（`AGENT_INSECURE_SSL=true` 可关）**。
   - 文件操作：禁 `..` 路径穿越（`_safe_join` 用 `commonpath`）+ `fs_write` 限制在 `workspace/` 内 + **禁访问 `.runtime`**；`fs_list` 过滤点开头目录（隐藏 `.runtime`）。
   - 策略文件 `workspace/memory/sandbox_policy.json` 只增不减（默认白名单不可移除，黑名单不可绕过），mtime 热加载。
9. **工具链热刷新**：`ToolProvider.get_tools()` 异步刷新外部插件工具（`mcp_registry.json` mtime 缓存 + 超时保护）+ 合并本地工具；`ToolProvider.get_tools_cached()` 同步只读缓存，供 `tools_node` 执行阶段用（不阻塞在 MCP 重连上）。`agent_node` 决策前刷新、`tools_node` 用缓存。本地工具 schema 在 `local_tool_adapter` 缓存，子进程重启失效。`tools_node` 用 `asyncio.gather` 并行调度同轮多工具；每工具执行耗时日志（`⏱️ xxx 执行耗时 0.xx s`）。
10. **文件即记忆 (File as State)**：`workspace/memory/` 分区（`user/` 用户画像偏好、`agent/skills/` 技能库、`agent/lessons/` 经验教训、`agent/memories/` 长期事实、`resources/` 外部资源、`daily_logs/` 日志），`index.md` 总索引注入系统提示。`skills/` 按 `SKILL.md` frontmatter 扫描，mtime 热刷新，渐进式披露（模型按需 `fs_read` 技能说明书）。`log_compressor` 技能合并 7 天前日志时用 `fs_write` 归档指针（不删原日志，绕开沙箱）。
11. **安全凭证隔离**：`EnvProvider` 扫描 `GITHUB_TOKEN`/`WEATHER_API_KEY`，`before_tool` 钩子在 `call_api` 调对应域名（统一 `hostname` 解析，带端口也能匹配）时自动注入 `Authorization` header；`mcp_client` 子进程 env 脱敏；工具调用日志对 `headers_json`/`body_json` 脱敏（`***REDACTED***`）。
12. **LLM 重试 + 实时流式**：`_ainvoke_with_retry` 对 transient error（timeout/503/429/overloaded）指数退避重试；`stream_trace` 实时 yield `tool_call`/`tool_result`/`text_done`/`meta`/`text` 事件（事件名常量在 `core/events.py`，引擎/UI/CLI/API 共用；`_parse_event` 统一解析 graph update），**客户端断开时 `finally` 幂等保存已执行消息**（`status=interrupted` 也落盘）。Streamlit 实时进度占位，SSE `/chat/stream` 转发（所有事件 data 统一 JSON 字符串）。
13. **运行时状态 SQLite（与记忆隔离）**：`workspace/.runtime/state.db` 存 `sessions` / `messages` / `traces` 三表（含 `message_count`/`tool_call_count`/`token_total` 统计），`RuntimeDB` 实现层在 `plugins/native_plugins/native/runtime_db.py`；`MemoryStore` 读写 SQLite。`.runtime` 对模型完全不可见（`fs_*` 沙箱拦、`fs_list` 隐藏、`python_execute` 运行时 `open` 拦、`run_shell` 输出过滤）。**跨进程续聊**：`engine._build_inputs` 在 checkpointer（`MemorySaver` 内存态）无该 session 状态时，从 `RuntimeDB` 的 `messages` 表恢复 history 注入 inputs（日志 `♻️ 从 RuntimeDB 恢复历史 N 条`）。
14. **会话管理**：Streamlit 侧边栏会话列表带统计（`N条`），支持切换、**重命名**、**删除**（删 `sessions`/`messages`/`traces` 三表）；CLI 交互式**懒创建**（首次提问才建会话，不产生空会话）。
15. **通用身份声明**：系统提示明确“你是 AgentOS 通用助手，外部 MCP 工具（如 Blender）只是用户任务涉及该领域时才调用；普通对话不要自称 XX 助手”。技能列表声明“技能是可调用 SOP，不是身份”。

---

## 📂 核心目录架构

```text
AgentOS-Next/
├── assets/                          # 📦 离线资源（tiktoken 离线词典 cl100k_base.tiktoken）
├── core/                            # 🧠 框架层（机制 + 契约，不含具体实现）
│   ├── definitions/                 # 服务键契约（10 个 @runtime_checkable Protocol）
│   │   ├── llm_provider.py / sandbox.py / workspace.py / memory_store.py
│   │   ├── tokenizer.py / tool_provider.py / mcp_client.py
│   │   └── prompt_provider.py / skill_router.py / env_provider.py
│   ├── mcp_engine/                  # MCP 通信底座（子进程隔离）
│   │   ├── mcp_client.py            # 子进程生命周期、JSON 行协议、超时重启、env 脱敏
│   │   ├── mcp_server.py            # 子进程工具宿主（scan_and_load mcp_servers；EOF 清理后台子进程）
│   │   ├── local_tool_adapter.py    # 本地工具定义 → LangChain StructuredTool（缓存 + 参数脱敏）
│   │   ├── external_tool_loader.py  # 外部 MCP 插件加载（mcp_registry.json mtime 缓存 + 超时保护）
│   │   └── mcp_host.py              # ToolProvider：合并本地 + 外部工具（get_tools / get_tools_cached）
│   ├── native/                      # 框架机制（不依赖具体实现）
│   │   ├── paths.py                 # 路径服务：锚点定位 + sys.frozen 兼容 + runtime_dir
│   │   ├── config.py                # IS_CLOUD / PROMPTS / NATIVE_CONF / TIME_LIMIT / MAX_AGENT_STEPS / SENSITIVE_KEYS / DEFAULT_MODEL / ALLOW_INSECURE_SSL
│   │   ├── llm_models.py            # 模型注册表（内置 + config/models.json 覆盖）
│   │   ├── context_manager.py       # 上下文打包：系统提示缓存 + 原生 tool 序列原子块截断 + 闭合校验
│   │   └── graph_builder.py         # 图构建：agent ⇄ tools（after_tools 看 finished）、并行工具、LLM 重试
│   ├── bootstrap.py                 # 统一启动（scan_and_load + init_environment + Runtime）
│   ├── engine.py                    # 引擎：图调度、_parse_event、_build_inputs 恢复注入、实时流式、断线幂等保存
│   ├── events.py                    # 事件名常量 + format_sse（engine/UI/CLI/API 共用）
│   ├── registry.py                  # 微内核（_registry_state 单例 + 幂等扫描 + expect 运行时校验）
│   └── logger.py                    # 统一日志
├── plugins/                         # 🔌 实现层（可替换）
│   ├── native_plugins/              # 内置原生实现
│   │   ├── native/                  # 实现类（均继承对应 Protocol）
│   │   │   ├── workspace.py / sandbox.py / memory_store.py / runtime_db.py
│   │   │   ├── tokenizer.py / env_provider.py / prompt_provider.py / skill_router.py
│   │   │   └── llm_provider.py      # LLMProvider（多模型路由；每次新建不缓存）
│   │   ├── native_plugins.py        # 服务注册（@service 工厂）
│   │   └── native_hookes.py         # 核心 before_tool 钩子（沙箱拦截 + call_api 凭证注入）
│   └── external_plugins/            # 第三方覆盖（override=True）+ 外部 MCP 适配钩子
│       └── external_hooks.py        # blender_cwd_fix（注入 os.chdir(workspace)）+ external_tool_path_fix（路径改写）
├── mcp_servers/                     # 🛠️ 工具实现（子进程隔离，9 个工具）
│   └── native_tools.py              # fs_read/write/append/list、run_shell、python_execute、call_api、finish_task、get_current_date
├── script/                          # ⚡ 启动脚本
│   ├── install.bat / install.sh
│   └── start.bat / stop.bat
├── skills/                          # 🛡️ 种子技能库（首次初始化复制到 workspace/memory/agent/skills/）
│   ├── github/                      # GitHub API 查询 SOP
│   ├── log_compressor/              # 日志压缩整理（归档指针，不删原日志）
│   └── skill_creator/               # 学习新技能并沉淀 SOP
├── UI/                              # 💻 Streamlit 微前端装配区
│   ├── ui_components/
│   │   ├── chat_ui.py               # 聊天 + 实时进度占位 + 最终回答（模块级 event loop）
│   │   ├── session_ui.py            # 会话管理（切换/重命名/删除 + 统计）
│   │   ├── file_upload_ui.py        # 文件上传到 outputs/
│   │   ├── artifacts_ui.py          # 产出预览（图片）
│   │   └── trace_ui.py              # 执行轨迹面板
│   └── ui_registry.py               # UI 组件注册表
├── workspace/                       # 🌟 Agent 数据根
│   ├── .runtime/                    # 🔒 运行时状态（模型不可见；git/docker 忽略）
│   │   └── state.db                 # SQLite: sessions / messages / traces
│   ├── memory/                      # 🧠 模型可读写的记忆区
│   │   ├── user/                    # profile.md / preferences.md
│   │   ├── agent/                   # skills/ lessons/ memories/
│   │   ├── resources/               # 外部知识 + index.md
│   │   ├── daily_logs/              # YYYY-MM-DD.md
│   │   ├── index.md                 # 记忆库总索引（注入系统提示）
│   │   ├── sandbox_policy.json      # 沙箱白名单扩展（可编辑热刷新）
│   │   └── mcp_registry.json        # 外部 MCP 插件注册表（可编辑热刷新）
│   └── outputs/                     # 产出区（代码/截图/CSV）
├── app.py                           # 💻 Streamlit 前端入口（set_page_config → bootstrap → UI 装配）
├── api_server.py                    # 🌐 FastAPI 后端（/chat、/chat/stream SSE；lifespan 做 bootstrap）
├── cli.py                           # ⌨️ 命令行入口（一次性/交互式懒创建/指定会话；长期 event loop）
├── Dockerfile / .dockerignore
├── README.md
└── requirements.txt
```

---

## 🧠 架构深度解析

### 1. 三层解耦：Definition / Provider / Consumer
* **Definition（`core/definitions/`）**：Protocol 契约（`@runtime_checkable`），声明每个服务键的接口。核心只依赖 Protocol。
* **Provider（`plugins/native_plugins/` + `plugins/external_plugins/`）**：实现类继承 Protocol，通过 `@service(key)` 注册；`override=True` 可覆盖。
* **Consumer（`core/`）**：`get(key, expect=Protocol)` 懒加载 + 运行时 `isinstance` 校验，不满足 log warning。换实现（远端沙箱 / S3 workspace / 其他 LLM）只写新插件，核心不动。

### 2. 双轨制核心机制：服务与钩子
* **服务（Service）**：`@service("xxx")` 注册工厂，`get()` 懒加载单例。如 `system.paths`、`llm.provider`、`tool.provider`、`mcp.client`、`system.sandbox`、`system.tokenizer`、`graph.builder`。
* **钩子（Hook）**：`@hook(Events.BEFORE_TOOL)` 挂载，`trigger_hook(event, ..., collect=, fail_closed=)` 触发。拦截语义（`collect=False`）用于 `before_tool` 沙箱；通知语义（`collect=True`）用于 `after_tool`/`on_tool_error`。`fail_closed=True` 时钩子异常返回拦截字符串。

### 3. 彻底的前后端分离
* **AgentEngine (`core/engine.py`)**：`chat()` 非流式 + `stream_trace()` 实时流式（边跑图边 yield `tool_call`/`tool_result`/`text_done`/`meta`/`text`），事件解析统一在 `_parse_event`，事件名常量在 `core/events.py`；`_build_inputs` 在 checkpointer 无状态时从 `RuntimeDB` 恢复 history 注入。
* **Streamlit UI (`UI/`)**：组件由 `ui_registry` 装配，调 `engine.stream_trace`，实时更新进度占位与最终回答；模块级长期 event loop；会话切换/重命名/删除。
* **FastAPI (`api_server.py`)**：`/chat` 非流式、`/chat/stream` SSE（`format_sse` 统一 JSON，转发 `tool_call`/`tool_result`/`text_done`/`meta`/`message`/`end`/`error`）；`lifespan` 做 bootstrap。
* **CLI (`cli.py`)**：不依赖 Streamlit，`bootstrap()` 起服务后直接跑；模块级长期 event loop；交互式懒创建会话。

### 4. 上下文与安全
* **原生 tool 序列 + 原子块截断**：云端直发原生 `tool_calls` + `ToolMessage`；`_select_native` 把 `AIMessage(tool_calls)` 和紧随 `ToolMessage` 绑为原子块，`_block_is_valid` 闭合校验丢弃未闭合/孤立块，防 API 400；`save_session_history` 按 `(user, assistant)` 轮次成对裁剪，只保留最终回答。
* **沙箱防御**：`run_shell` 黑名单 + 白名单 + 子命令 deny + 重定向禁工作区外 + 输出过滤 `.runtime`；`python_execute` **AST 检查**（模块/调用/属性禁止）+ `open()` 动态路径放行但**沙箱注入运行时 `open` 包装**（workspace 内 + 禁 `.runtime`）；`call_api` 仅 GET + 内网禁令 + 域名白名单 + 默认 SSL 校验；文件操作禁 `..`（`commonpath`）+ 禁 `.runtime`。策略文件 `sandbox_policy.json` 只增不减。
* **防死循环与截断**：`MAX_AGENT_STEPS`（默认 25）软上限；`recursion_limit`（默认 60）硬上限；`tool_output_limit` 截断；`tools_node` 并行调度 + 单轮最大工具数限制。
* **LLM 重试**：`_ainvoke_with_retry` 对 transient error 指数退避 3 次。
* **断线兜底**：`stream_trace` `try/finally` 幂等保存，客户端提前断开也保留已执行消息。

### 5. 文件即记忆 & 渐进式披露
* `workspace/memory/index.md` 总索引注入系统提示（截断 1000 字符），模型按索引调 `fs_read` 读具体文件。
* 技能库在 `skills/`（种子）→ 首次初始化复制到 `workspace/memory/agent/skills/`；`SKILL.md` frontmatter（name/description）被扫描注入技能目录；模型按需 `fs_read skills/<name>/SKILL.md` 读 SOP。新增/改/删技能 mtime 热刷新。
* 策略文件（`sandbox_policy.json`、`mcp_registry.json`）也在 `memory/` 下，模型可用 `fs_write` 直接改，下一轮热生效。
* 记忆条目建议带 YAML frontmatter（`name`/`description`/`tags`/`created`/`last_accessed`/`importance`/`maturity`），供未来检索。`log_compressor` 合并旧日志用归档指针覆盖（不删原文件）。

### 6. 运行时状态 SQLite（`.runtime/state.db`）
* `sessions`：`session_id` / `name` / `created_at` / `updated_at` / `message_count` / `tool_call_count` / `token_total`
* `messages`：会话历史（纯文本 user/assistant 轮次；`save_session_history` 成对裁剪 + 只留最终回答）
* `traces`：完整执行轨迹（含 `tool_calls` / `tool_call_id` / `tool_name`，供调试/追溯）
* 与 `memory/` 严格隔离：`.runtime` 对模型完全不可见（`fs_*` 沙箱拦、`fs_list` 隐藏、`python_execute` 运行时 `open` 拦、`run_shell` 输出过滤）
* 跨进程续聊：`engine._build_inputs` 检测到 checkpointer（`MemorySaver` 内存态）无该 session 状态时，从 `messages` 表恢复 history 注入 inputs（`♻️ [引擎] 从 RuntimeDB 恢复历史 N 条`）

---

## ⚙️ 进阶配置

### 环境变量
| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填，云端主脑认证 |
| `USE_CLOUD_MODEL` | `true`（默认）云端 DeepSeek；`false` 本地 Ollama |
| `AGENT_MODEL` | 选填，默认模型名（如 `deepseek-chat`/`deepseek-reasoner`/`gpt-4o-mini`）；空则用模型注册表第一个 |
| `AGENT_BASE_DIR` | 选填，项目根目录（默认锚点自动定位） |
| `AGENT_WORKSPACE_DIR` | 选填，工作区路径（默认 `<base>/workspace`） |
| `AGENT_TIME_LIMIT` | 选填，工具/命令执行超时秒（默认 120） |
| `AGENT_MAX_STEPS` | 选填，Agent 软步数上限（默认 25） |
| `AGENT_SENSITIVE_KEYS` | 选填，子进程 env 脱敏清单（逗号分隔；默认 `GITHUB_TOKEN,WEATHER_API_KEY,DEEPSEEK_API_KEY`） |
| `AGENT_INSECURE_SSL` | 选填，`call_api` 关闭 SSL 证书校验（默认关；仅调试自签名时设 `true`） |
| `GITHUB_TOKEN` / `WEATHER_API_KEY` | 选填，`call_api` 调对应域名时自动注入 Authorization |

### 模型配置（`config/models.json`，可选）
在项目根 `config/models.json` 追加/覆盖模型条目：
```json
{
  "my-local-model": {
    "provider": "ollama",
    "model": "qwen3.5:9b",
    "num_ctx": 8192
  },
  "my-gpt": {
    "provider": "openai_compat",
    "model": "gpt-4o-mini",
    "base_url": "https://api.openai.com/v1",
    "api_key_env": "OPENAI_API_KEY"
  }
}
```
然后 `AGENT_MODEL=my-gpt` 启动。
> 注：`models.json` 在进程启动时加载一次，修改后需重启进程生效（与 `mcp_registry.json`/`sandbox_policy.json` 的热刷新不同）。

### 运行后端 API 模式
```bash
python api_server.py
# 访问 http://127.0.0.1:8080/docs 查看 Swagger 接口文档
```
接口：
- `POST /chat`：非流式对话，返回 `{status, response}`
- `POST /chat/stream`：SSE 流式

**SSE 事件协议**（所有事件 `data` 均为 JSON 字符串，前端统一 `JSON.parse`）：
| event | data |
|---|---|
| `tool_call` | `{"name","args","time","desc"}` |
| `tool_result` | `{"preview","time","desc"}` |
| `text_done` | `{"time","desc"}` |
| `meta` | `{"status","traces"}` |
| `message` | `{"text"}`（最终回答） |
| `end` | `{"status":"done"}` |
| `error` | `{"error"}` |

> 注：`message` 的 `text` 若含换行，SSE 传输层会按 `\n` 拆成多个 `data:` 行，前端 `EventSource` 会自动拼回同一字符串，`JSON.parse` 后仍是完整的 `{"text": "..."}`。

### 扩展能力（模型自改，热生效）
- **扩沙箱白名单**：编辑 `workspace/memory/sandbox_policy.json`：
  ```json
  {"extra_allowed_commands": ["ffmpeg"], "extra_allowed_domains": ["api.example.com"]}
  ```
- **装外部 MCP 插件**：编辑 `workspace/memory/mcp_registry.json`：
  ```json
  {"browser": {"command": "npx.cmd", "args": ["-y", "@modelcontextprotocol/server-puppeteer"], "transport": "stdio"}}
  ```
- **扩展技能**：在 `workspace/memory/agent/skills/<name>/SKILL.md` 写 frontmatter（name/description）+ SOP；模型渐进披露按需读。

---

## 🗺️ 下一步演进规划 (Roadmap to V5.0)
1. **多端接入**：基于 `AgentEngine` 和 FastAPI 开发 Web 前端（Vue/React）、IDE 插件。
2. **梦境调度器**：后台定时任务，夜间自动反思 `daily_logs` 并折叠记忆（需常驻环境；已有 `log_compressor` 技能可复用）。
3. **真持久化 Checkpointer**：当前图状态仍用 `MemorySaver`（进程内）+ `RuntimeDB` 恢复注入；如需跨进程恢复**工具级图状态**（`ToolMessage`/`steps`），可上 `AsyncSqliteSaver`（`requirements.txt` 已预留 `langgraph-checkpoint-sqlite` 注释，落地时取消注释）。
4. **多 Agent Profile**：按场景切工具集/沙箱等级/模型/提示词（chat strict / coder normal / painter creative…），全局 switch，不绑 session。
5. **结构化记忆检索**：记忆库文件数 > 100 时引入标签索引（frontmatter `tags`/`summary`）。
6. **桌面打包**：PyInstaller/Nuitka 打包 `cli.py`/`api_server.py` 为 exe，`paths.py` 已预留 `sys.frozen`；Electron/Tauri 壳调本地 HTTP。

---

## 🤝 贡献与反馈
欢迎提交 Issue 或 Pull Request。如果你觉得这个项目有意思，请点一个 ⭐ Star！