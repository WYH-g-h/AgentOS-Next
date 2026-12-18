```markdown
# 🤖 AgentOS-Next: 极简微内核个人 AI Agent 操作系统

AgentOS-Next 是一个基于 **LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端 / 本地 Ollama)** 构建的个人 AI Agent 操作系统。

项目抛弃“向量库 + 后台小模型提炼”的臃肿架构，坚持 **“极简原语 + 文件即记忆 (File as State)”** 哲学：微内核做服务/钩子/工具发现，原生 tool 序列驱动图执行，沙箱兜底安全，记忆与策略全部落成可编辑文件并热刷新。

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

   # Mac/Linux
   docker run -d -p 8501:8501 -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os
   ```
3. 启动独立 API 服务：
   ```bash
   docker run -d -p 8080:8080 -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os python api_server.py
   ```
4. Windows 便捷操作：`script/start.bat` 一键启动，`script/stop.bat` 一键清理。

---

## ✨ 核心特性

1. **后端微内核 (Backend Microkernel)**：`registry.py` 提供 `@service` / `@hook` / `@tool` 装饰器 + `scan_and_load` 扫描，依赖注入、懒加载单例、幂等扫描。核心不硬编码具体实现。
2. **事件钩子 (Event Hooks)**：`@hook` 挂载生命周期钩子（`before_llm` / `after_llm` / `before_tool` / `after_tool` / `on_tool_error`）。拦截型（`collect=False`，遇非 None 短路）+ 通知型（`collect=True`，跑完所有）；`before_tool` 支持 `fail_closed=True`（钩子异常拒绝放行，安全兜底）。
3. **全端引擎分离**：`core/engine.py` 作为中间层，接管图调度、轨迹收集、记忆保存。Streamlit UI 与 FastAPI 完全剥离，双端共用同一套引擎。`stream_trace` 实时 yield `tool_call` / `tool_result` / `text_done` / `meta` / `text` 事件。
4. **原生 tool 序列（云端）+ 闭合校验**：云端（DeepSeek）直发原生 `AIMessage(tool_calls)` + `ToolMessage`，不折叠成文本（避免模型复读）；`_select_native` 按原子块截断（`AIMessage(tool_calls)` + 紧随 `ToolMessage` 整块保留/丢弃），闭合校验防 API 400。
5. **沙箱兜底（无审批）**：`LocalSandbox` 三层防御——黑名单正则（`DANGEROUS_PATTERNS`）+ 命令白名单 + 子命令黑名单（`git push/reset/clean/rebase/checkout`、`npm publish`、`pip uninstall`、`curl -X/-d`）+ `python_execute` 高危片段黑名单（`subprocess`/`importlib`/`os.remove`/`shutil.rmtree` 等）+ `call_api` 仅 GET + 内网域名禁令 + 路径穿越禁令。
6. **策略文件热刷新**：
   - `workspace/memory/sandbox_policy.json`：沙箱白名单扩展（`extra_allowed_commands` / `extra_allowed_domains`，只增不减，黑名单不可绕过），mtime 缓存热加载。
   - `workspace/memory/mcp_registry.json`：外部 MCP 插件注册表，mtime 缓存热刷新（改注册表下一轮自动连接，无需重启）。
7. **工具链热刷新**：`ToolProvider.get_tools()` 每次刷新外部插件工具（mtime 缓存）+ 合并本地工具（本地工具 schema 在 `local_tool_adapter` 缓存，子进程重启失效）。`tools_node` 用 `asyncio.gather` 并行调度同轮多工具。
8. **文件即记忆 (File as State)**：`workspace/memory/` 分区（`user/` 用户画像偏好、`agent/skills/` 技能库、`agent/lessons/` 经验教训、`agent/memories/` 长期事实、`resources/` 外部资源、`daily_logs/` 日志），`index.md` 总索引注入系统提示。`skills/` 按 `SKILL.md` frontmatter 扫描，mtime 热刷新，渐进式披露（模型按需 `fs_read` 技能说明书）。
9. **安全凭证隔离**：`EnvProvider` 扫描 `GITHUB_TOKEN`/`WEATHER_API_KEY`，`before_tool` 钩子在 `call_api` 调对应域名时自动注入 `Authorization` header；`mcp_client` 子进程 env 脱敏（pop 敏感 key）；工具调用日志对 `headers_json`/`body_json` 脱敏（`***REDACTED***`）。
10. **LLM 重试 + 工具耗时观测**：`_ainvoke_with_retry` 对 transient error（timeout/503/429/overloaded 等）指数退避重试；`tools_node` 记录每个工具执行耗时（`⏱️ xxx 执行耗时 0.xx s`）。
11. **实时交互**：Streamlit 侧 `⏳ 思考中...` → 实时进度（`🎯 调用工具 X` / `⚙️ 工具执行完毕` / `💬 正在组织回答...`）→ 最终回答；SSE `/chat/stream` 转发 `tool_call` / `tool_result` / `text_done` / `meta` / `message` / `end` 事件。

## 📂 核心目录架构

```text
AgentOS-Next/
├── assets/                          # 📦 离线资源（tiktoken 离线词典 cl100k_base.tiktoken）
├── core/                            # 🧠 微内核与系统底座
│   ├── engine.py                    # 🚀 引擎：图调度、实时流式事件、轨迹收集、记忆保存
│   ├── registry.py                  # 绝对核心：服务/钩子/工具装饰器、扫描（幂等）、并发锁
│   ├── logger.py                    # 统一日志（时间戳 + 级别）
│   ├── mcp_engine/                  # MCP 通信底座（子进程隔离）
│   │   ├── mcp_client.py            # 子进程生命周期、JSON 行协议、超时重启、env 脱敏
│   │   ├── mcp_server.py            # 子进程工具宿主（scan_and_load mcp_servers）
│   │   ├── local_tool_adapter.py    # 本地工具定义 → LangChain StructuredTool（带缓存 + 参数脱敏）
│   │   ├── external_tool_loader.py  # 外部 MCP 插件加载（mcp_registry.json mtime 缓存 + 超时保护）
│   │   └── mcp_host.py              # ToolProvider：合并本地 + 外部工具、按 IS_CLOUD 过滤
│   └── native/                      # 🌟 原生纯逻辑组件（依赖注入）
│       ├── paths.py                 # 路径服务：锚点定位（requirements.txt 等）、主/子进程共用
│       ├── config.py                # 配置：IS_CLOUD、提示词 PROMPTS、MODE_CONFIG/NATIVE_CONF、TIME_LIMIT、MAX_AGENT_STEPS、SENSITIVE_KEYS
│       ├── workspace.py             # 工作区：目录初始化、index.md、mcp_registry/sandbox_policy 模板、技能 mtime 扫描
│       ├── context_manager.py       # 上下文打包：系统提示缓存 + 原生 tool 序列原子块截断 + 闭合校验
│       ├── prompt_provider.py       # 提示词拼装：base prompt + 记忆索引 + 技能目录 + cache_key
│       ├── skill_router.py          # 技能路由（动态调 workspace.list_skills）
│       ├── memory_store.py          # 会话历史（sessions/*.json）与执行轨迹（traces/*.json）
│       ├── tokenizer.py             # 统一 token 计数（离线词典优先）
│       ├── sandbox.py               # 🛡️ 沙箱：黑/白名单 + 子命令 deny + python 黑名单 + call_api 方法限制 + 策略文件 mtime
│       ├── env_provider.py          # 🔐 环境变量/凭证扫描
│       └── graph_builder.py         # 图构建：agent ⇄ tools（after_tools 看 finished）、并行工具、LLM 重试、耗时日志
├── UI/                              # 💻 微前端装配区（Streamlit）
│   ├── ui_components/
│   │   ├── chat_ui.py               # 聊天 + 实时进度占位 + 最终回答
│   │   ├── session_ui.py            # 会话管理（切换时清 traces/status）
│   │   ├── file_upload_ui.py        # 文件上传到 outputs/
│   │   ├── artifacts_ui.py          # 产出预览（图片）
│   │   └── trace_ui.py              # 执行轨迹面板
│   └── ui_registry.py               # UI 组件注册表
├── plugins/                         # 🔌 插件装配区
│   └── native_plugins/
│       ├── native_plugins.py        # 服务注册（paths/workspace/llm/tool.provider/mcp.client/...）
│       └── native_hookes.py         # before_tool 沙箱钩子 + call_api 凭证注入
├── mcp_servers/                     # 🛠️ 本地工具仓库（子进程隔离，9 个工具）
│   └── native_tools.py              # fs_read/write/append/list、run_shell、python_execute、call_api、finish_task、get_current_date
├── script/                          # ⚡ 启动脚本
│   ├── install.bat / install.sh
│   └── start.bat / stop.bat
├── skills/                          # 🛡️ 种子技能库（首次初始化复制到 workspace/memory/agent/skills/）
│   ├── github/                      # GitHub API 查询 SOP
│   ├── log_compressor/              # 日志压缩整理
│   └── skill_creator/               # 学习新技能并沉淀 SOP
├── workspace/                       # 🌟 Agent 唯一数据源
│   ├── memory/
│   │   ├── user/                    # profile.md / preferences.md
│   │   ├── agent/                   # skills/ lessons/ memories/
│   │   ├── resources/               # 外部知识 + index.md
│   │   ├── daily_logs/              # YYYY-MM-DD.md
│   │   ├── sessions/                # 会话历史 JSON
│   │   ├── traces/                  # 执行轨迹 JSON
│   │   ├── index.md                 # 记忆库总索引（注入系统提示）
│   │   ├── sandbox_policy.json      # 沙箱白名单扩展（可编辑热刷新）
│   │   └── mcp_registry.json        # 外部 MCP 插件注册表（可编辑热刷新）
│   └── outputs/                     # 产出区（代码/截图/CSV）
├── app.py                           # 💻 Streamlit 前端入口
├── api_server.py                    # 🌐 FastAPI 后端（/chat、/chat/stream SSE）
├── Dockerfile / .dockerignore
├── README.md
└── requirements.txt
```

---

## 🧠 架构深度解析

### 1. 双轨制核心机制：服务与钩子
* **服务（Service）**：静态的管子。`@service("xxx")` 注册工厂，`get()` 懒加载单例。如 `system.paths`、`llm.base`、`tool.provider`、`mcp.client`、`system.sandbox`、`system.tokenizer`、`graph.builder`。
* **钩子（Hook）**：动态的过滤节点。`@hook(Events.BEFORE_TOOL)` 挂载，`trigger_hook(event, ..., collect=, fail_closed=)` 触发。拦截语义（`collect=False`，遇非 None 短路）用于 `before_tool` 沙箱；通知语义（`collect=True`，跑完所有）用于 `after_tool`/`on_tool_error`。`fail_closed=True` 时钩子异常返回拦截字符串（沙箱崩了拒绝放行）。

### 2. 彻底的前后端分离
* **AgentEngine (`core/engine.py`)**：`chat()` 非流式 + `stream_trace()` 实时流式（边跑图边 yield `tool_call`/`tool_result`/`text_done`/`meta`/`text`），内部 `_save` 落盘记忆。
* **Streamlit UI (`UI/`)**：组件由 `ui_registry` 装配，调 `engine.stream_trace`，实时更新进度占位与最终回答。
* **FastAPI (`api_server.py`)**：`/chat` 非流式、`/chat/stream` SSE（转发 `tool_call`/`tool_result`/`meta`/`message`/`end`）。

### 3. 上下文与安全
* **原生 tool 序列 + 原子块截断**：云端直发原生 `tool_calls` + `ToolMessage`；`_select_native` 把 `AIMessage(tool_calls)` 和紧随 `ToolMessage` 绑为原子块（整块保留/丢弃），`_block_is_valid` 闭合校验丢弃未闭合/孤立块，防 API 400。
* **沙箱三层防御**：黑名单正则 → 命令白名单 → 子命令黑名单；`python_execute` 高危片段黑名单；`call_api` 仅 GET + 内网禁令 + 域名白名单；文件操作禁 `..`（`_safe_join` 用 `commonpath`）。策略文件 `sandbox_policy.json` 只增不减（默认白名单不可移除，黑名单不可绕过）。
* **防死循环与截断**：`MAX_AGENT_STEPS`（默认 25）软上限；`recursion_limit`（默认 60）硬上限；`tool_output_limit` 截断；`tools_node` 并行调度 + 单轮最大工具数限制。
* **LLM 重试**：`_ainvoke_with_retry` 对 transient error 指数退避 3 次。

### 4. 文件即记忆 & 渐进式披露
* `workspace/memory/index.md` 总索引注入系统提示（截断 1000 字符），模型按索引调 `fs_read` 读具体文件。
* 技能库在 `skills/`（种子）→ 首次初始化复制到 `workspace/memory/agent/skills/`；`SKILL.md` frontmatter（name/description）被扫描注入技能目录；模型按需 `fs_read skills/<name>/SKILL.md` 读 SOP。新增/改/删技能 mtime 热刷新，下一轮系统提示自动更新。
* 策略文件（`sandbox_policy.json`、`mcp_registry.json`）也在 `memory/` 下，模型可用 `fs_write` 直接改，下一轮热生效（沙箱 mtime / 外部工具 mtime）。

---

## ⚙️ 进阶配置

### 环境变量
| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填，云端主脑认证 |
| `USE_CLOUD_MODEL` | `true`（默认）云端 DeepSeek；`false` 本地 Ollama |
| `AGENT_BASE_DIR` | 选填，项目根目录（默认锚点自动定位） |
| `AGENT_WORKSPACE_DIR` | 选填，工作区路径（默认 `<base>/workspace`） |
| `AGENT_TIME_LIMIT` | 选填，工具/命令执行超时秒（默认 120） |
| `AGENT_MAX_STEPS` | 选填，Agent 软步数上限（默认 25） |
| `AGENT_SENSITIVE_KEYS` | 选填，子进程 env 脱敏清单（逗号分隔；默认 `GITHUB_TOKEN,WEATHER_API_KEY,DEEPSEEK_API_KEY`） |
| `GITHUB_TOKEN` / `WEATHER_API_KEY` | 选填，`call_api` 调对应域名时自动注入 Authorization |

### 运行后端 API 模式
```bash
python api_server.py
# 访问 http://127.0.0.1:8080/docs 查看 Swagger 接口文档
```
接口：
- `POST /chat`：非流式对话，返回 `{status, response}`
- `POST /chat/stream`：SSE 流式，事件 `tool_call` / `tool_result` / `text_done` / `meta` / `message` / `end` / `error`

### 扩展能力（模型自改，热生效）
- **扩沙箱白名单**：编辑 `workspace/memory/sandbox_policy.json`：
  ```json
  {"extra_allowed_commands": ["ffmpeg"], "extra_allowed_domains": ["api.example.com"]}
  ```
- **装外部 MCP 插件**：编辑 `workspace/memory/mcp_registry.json`：
  ```json
  {"browser": {"command": "npx.cmd", "args": ["-y", "@modelcontextprotocol/server-puppeteer"], "transport": "stdio"}}
  ```

---

## 🗺️ 下一步演进规划 (Roadmap to V5.0)
1. **多端接入**：基于 `AgentEngine` 和 FastAPI 开发 Web 前端（Vue/React）、IDE 插件。
2. **梦境调度器**：后台定时任务，夜间自动反思 `daily_logs` 并折叠记忆（已有 `log_compressor` 技能可复用）。
3. **持久化 Checkpointer**：`AsyncSqliteSaver` + 单次 `asyncio.run` 内 `async with`，实现重启后旧会话续聊（当前 `MemorySaver` 内存态，重启丢图状态）。
4. **多 Agent Profile**：按场景切工具集/沙箱等级/模型/提示词（chat strict / coder normal / painter creative…），全局 switch，不绑 session。
5. **结构化记忆检索**：记忆库文件数 > 100 时引入标签索引。

---

## 🤝 贡献与反馈
欢迎提交 Issue 或 Pull Request。如果你觉得这个项目有意思，请点一个 ⭐ Star！