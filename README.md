```markdown
# 🤖 AgentOS-Next: 极简微内核个人 AI Agent 操作系统

AgentOS-Next 是一个基于 **LangGraph + MCP (Model Context Protocol) + 多模型路由** 构建的个人 AI Agent 操作系统。

项目抛弃“向量库 + 后台小模型提炼”的臃肿架构，坚持 **“极简原语 + 文件即记忆 (File as State)”** 哲学：微内核做服务/钩子/工具发现，原生 tool 序列驱动图执行，沙箱兜底安全，记忆与策略全部落成可编辑文件并热刷新；**运行时状态（会话/轨迹/统计）落 SQLite**，与模型可读写的 `memory/` 严格隔离；**路径权限分级**（`config/permissions.json`，模型不可写）与**多 Agent Profile**（`config/profiles.json`）支撑不同场景。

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
2. **服务键契约层 (Definitions)**：`core/definitions/` 定义 `@runtime_checkable` Protocol（`llm_provider`/`sandbox`/`workspace`/`memory_store`/`tokenizer`/`tool_provider`/`mcp_client`/`prompt_provider`/`skill_router`/`env_provider`/`paths`/`context_compressor`/`profile`）。Consumer 侧按 Protocol 标注类型 + `get(key, expect=Protocol)` 运行时 `isinstance` 校验（不满足 log warning），Provider 侧继承对应 Protocol。
3. **原生实现插件化**：原生实现类（`LocalFileWorkspace`/`LocalSandbox`/`MemoryStore`/`RuntimeDB`/`Tokenizer`/`EnvProvider`/`PromptProvider`/`SkillRouter`/`LLMProvider`/`ContextCompressor`/`ProfileProvider`）放在 `plugins/native_plugins/native/`，通过 `@service` 注册；`plugins/external_plugins/` 可 `override=True` 覆盖任意服务。核心 `core/` 只剩框架机制（`registry`/`engine`/`events`/`bootstrap`/`mcp_engine`/`native/{paths,config,context_manager,graph_builder}`）。
4. **事件钩子 (Event Hooks)**：`@hook` 挂载生命周期钩子（`before_llm`/`after_llm`/`before_tool`/`after_tool`/`on_tool_error`）。拦截型（`collect=False`，遇非 None 短路）+ 通知型（`collect=True`，跑完所有）；`before_tool` 支持 `fail_closed=True`（钩子异常拒绝放行，安全兜底）。核心钩子在 `native_hookes.py`（沙箱 + 凭证注入）+ `context_hooks.py`（`before_llm` 上下文压缩），外部 MCP 适配钩子在 `external_plugins/external_hooks.py`（Blender cwd 注入 / 外部工具路径改写）。
5. **统一启动 + 三入口**：`core/bootstrap.py` 的 `bootstrap()` 统一 `scan_and_load` + `workspace.init_environment()` + 构造 `AgentEngine`；`app.py`（Streamlit）、`api_server.py`（FastAPI，`lifespan` 阶段 bootstrap，`--reload` 不双启）、`cli.py`（CLI，交互式懒创建会话）共用。`paths.py` 已预留 `sys.frozen`（PyInstaller `_MEIPASS` + exe 同级 `workspace`）。
6. **多模型路由 (LLMProvider)**：`core/native/llm_models.py` 注册表（内置 + `config/models.json` 覆盖；含 `context_window` 字段）+ `LLMProvider`（按模型名构造 `ChatOpenAI`/`ChatOllama` 实例；**每次新建不缓存**，避免 httpx AsyncClient 绑定旧 event loop 导致 `Event loop is closed`）。`AGENT_MODEL` 环境变量指定默认模型；Profile 的 `model` 字段可覆盖；`graph_builder.agent_node` 每次 `get("llm.provider").get()` 取当前默认。
7. **原生 tool 序列（云端）+ 闭合校验**：云端直发原生 `AIMessage(tool_calls)` + `ToolMessage`，不折叠成文本（避免模型复读）；`_select_native` 按原子块截断（`AIMessage(tool_calls)` + 紧随 `ToolMessage` 整块保留/丢弃），`_block_is_valid` 闭合校验防 API 400。`save_session_history` 按 `(user, assistant)` 轮次成对裁剪，且**只保留最终回答**（无 `tool_calls` 的 `AIMessage` 或 `finish_task` 的 summary），不把中间过程文本写进会话历史。
8. **工具分层（元工具 / 提效工具）**：
   - `mcp_servers/meta_tools.py`（元工具，兜底原语）：`run_shell`、`python_execute`、`call_api`
   - `mcp_servers/efficiency_tools.py`（提效工具，高频封装）：`fs_read`/`fs_write`/`fs_append`/`fs_list`、`finish_task`、`get_current_date`
   - `python_execute` 加 `is_background`；`run_shell` 智能解码（UTF-8 失败回退系统编码，修 Windows GBK 乱码）+ 输出过滤 `.runtime` 行
9. **沙箱兜底 + 路径权限分级**：
   - `config/permissions.json`（项目根，**模型不可写**）：`path_mode`（`workspace`/`read_ext`/`full`）+ `extra_allowed_paths`（`{path, mode: read|write}`）
   - `fs_*`：`confine` 转绝对路径 → `check_path(read/write)` → 改写 args 为绝对路径传子进程；子进程 `_safe_join` 信任已校验的绝对路径
   - `run_shell`：命令黑名单 + 白名单 + 子命令 deny + 重定向禁工作区外 + **路径 token 提取（shlex）按命令语义判 read/write 走 `check_path`**（`dir`/`ls`→read；`echo`/`mkdir`/重定向→write；`copy`/`move` 源 read 目标 write；`curl -o`→write）+ 后台进程清理 + 输出过滤 `.runtime`
   - `python_execute`：**AST 检查**（禁模块/调用/危险属性）+ 放行时**沙箱注入运行时 `open`/`sqlite3.connect` 包装**（按 `path_mode` + `extra_allowed_paths` 校验，禁 `.runtime`）
   - `call_api`：默认 GET/HEAD/OPTIONS（写方法由 `sandbox_policy.json` 的 `extra_allowed_methods` 解锁）+ 内网禁令 + 域名白名单 + 默认 SSL 校验；`HTTPError`/`URLError` 字符串返回（读出响应体，避免模型把 404 当参数错反复重试）
   - 文件操作禁 `..` 路径穿越 + 禁 `.runtime`；`fs_list` 过滤点开头目录
   - `memory/sandbox_policy.json` 只增不减（命令/域名/方法扩展，模型可写热刷新）
10. **工具链热刷新**：`ToolProvider.get_tools()` 异步刷新外部插件工具（`mcp_registry.json` mtime 缓存 + 超时保护）+ 合并本地工具；`get_tools_cached()` 同步只读缓存供 `tools_node` 用。`agent_node` 决策前刷新、`tools_node` 用缓存。`tools_node` 用 `asyncio.gather` 并行调度同轮多工具 + **结构指纹重复检测**（`call_api` 按 method+host+path 忽略 query 变体、`fs_*` 按路径、`run_shell` 按命令首段、`python_execute` 按 code 前 200 字符 md5；连续 3 次同指纹拦截）。
11. **文件即记忆 (File as State)**：`workspace/memory/` 分区（`user/`、`agent/{skills,lessons,memories}/`、`resources/`、`daily_logs/`），`index.md` 总索引注入系统提示。种子技能（`skills/`）的目录稳定注入 system prompt（`SkillRouter` 只扫种子技能 frontmatter，`skill_prompt` 拆 header+footer）；运行时技能（`memory/agent/skills/`，用户下载/创建/拉取）**不进 system prompt**，靠 `skill_prompt` footer 引导模型 `fs_list`/`fs_read` 按需发现。种子技能仍复制到 workspace（模型 `fs_read skills/xxx/SKILL.md` 可读）。
12. **上下文压缩（规则层，确定性）**：`context.compressor` 服务 + `before_llm` 钩子（原地改 `state["messages"]`，不影响图状态）。5 步：分类打标 → 保护区（最近 N 轮 user + 最后 K 个原子块）→ 高优先级保留（`【决策】`/`【验证】`/`【TODO】`/`finish_task`/`fs_write`/`❌` 失败路径）→ 低优先级 ToolMessage 头尾+结构摘要（**不落盘**）→ 预算循环（按原子块激进丢弃，保底不失忆）。阈值按**模型 `context_window` × 0.5 / × 0.75** 算（1M 窗口 → soft 524288 / hard 786432，日常不触发），env `AGENT_COMPRESS_SOFT_LIMIT`/`HARD_LIMIT` 可覆盖；Profile 的 `history_token_budget` 动态覆盖（`_current_limits()` 每次读，切 profile 立即生效）。
13. **多 Agent Profile**：`config/profiles.json`（项目根，模型不可写）：`default` + `profiles.{id}`，字段 `model`/`allowed_tools`/`blocked_tools`/`path_mode`/`system_prompt_extra`/`history_token_budget`。`system.profile` 服务（mtime 热加载 + 全局 `current_id` + `switch`）。五接点：模型（`_resolve_name`）、工具（`_apply_profile_tool_filter`，allowed 白名单 + blocked 黑名单）、沙箱（`_effective_path_mode`，Profile `path_mode` 非 null 覆盖全局 `permissions.json`）、提示词（追加 `system_prompt_extra`，`cache_key` 含 profile_id）、压缩预算（动态覆盖）。
14. **LLM 重试 + 实时流式**：`_ainvoke_with_retry` 对 transient error 指数退避 3 次；`stream_trace` 实时 yield `tool_call`/`tool_result`/`text_done`/`meta`/`text`（事件名常量在 `core/events.py`，`_parse_event` 统一解析），**客户端断开时 `finally` 幂等保存**（`status=interrupted` 也落盘）。Streamlit 实时进度占位，SSE `/chat/stream` 转发（所有事件 data 统一 JSON 字符串）。
15. **运行时状态 SQLite（与记忆隔离）**：`workspace/.runtime/state.db` 存 `sessions` / `messages` / `traces` 三表（含 `message_count`/`tool_call_count`/`token_total` 统计），`RuntimeDB` 在 `plugins/native_plugins/native/runtime_db.py`。`.runtime` 对模型完全不可见（`fs_*` 拦、`fs_list` 隐藏、`python_execute` open/sqlite3 拦、`run_shell` 输出过滤）。**跨进程续聊**：`engine._build_inputs` 在 checkpointer 无该 session 状态时，从 `messages` 表恢复 history 注入（`♻️ 从 RuntimeDB 恢复历史 N 条`）。
16. **会话管理**：Streamlit 侧边栏会话列表带统计（`N条`），支持切换、**重命名**、**删除**（删三表）；CLI 交互式**懒创建**（首次提问才建会话）。
17. **通用身份声明**：系统提示明确“你是 AgentOS 通用助手，外部 MCP 工具只是任务涉及该领域时才调用；普通对话不要自称 XX 助手”。技能列表声明“技能是可调用 SOP，不是身份”。

---

## 📂 核心目录架构

```text
AgentOS-Next/
├── assets/                          # 📦 离线资源（tiktoken 离线词典 cl100k_base.tiktoken）
├── config/                          # ⚙️ 全局配置（模型不可写，宿主侧维护）
│   ├── models.json                  # 模型注册表覆盖/追加（可选）
│   ├── permissions.json             # 路径权限：path_mode + extra_allowed_paths
│   └── profiles.json                # 多 Agent Profile：default + profiles.{id}
├── core/                            # 🧠 框架层（机制 + 契约，不含具体实现）
│   ├── definitions/                 # 服务键契约（@runtime_checkable Protocol）
│   │   ├── llm_provider.py / sandbox.py / workspace.py / memory_store.py
│   │   ├── tokenizer.py / tool_provider.py / mcp_client.py
│   │   ├── prompt_provider.py / skill_router.py / env_provider.py
│   │   └── paths.py / context_compressor.py / profile.py
│   ├── mcp_engine/                  # MCP 通信底座（子进程隔离）
│   │   ├── mcp_client.py / mcp_server.py / local_tool_adapter.py
│   │   ├── external_tool_loader.py
│   │   └── mcp_host.py              # ToolProvider + _apply_profile_tool_filter
│   ├── native/                      # 框架机制
│   │   ├── paths.py / config.py / llm_models.py
│   │   ├── context_manager.py
│   │   └── graph_builder.py         # 图构建 + _structural_sig 重复检测 + recent_calls
│   ├── bootstrap.py / engine.py / events.py / registry.py / logger.py
├── plugins/                         # 🔌 实现层（可替换）
│   ├── native_plugins/
│   │   ├── native/                  # workspace / sandbox / memory_store / runtime_db
│   │   │   ├── tokenizer / env_provider / prompt_provider / skill_router
│   │   │   ├── llm_provider.py
│   │   │   ├── context_compressor.py   # 规则压缩器（按模型窗口/Profile 预算）
│   │   │   └── profile_provider.py     # 多 Agent Profile 服务
│   │   ├── native_plugins.py        # 服务注册
│   │   ├── native_hookes.py         # 核心 before_tool（沙箱 + 凭证注入）
│   │   └── context_hooks.py         # before_llm 上下文压缩钩子
│   └── external_plugins/
│       └── external_hooks.py        # blender_cwd_fix + external_tool_path_fix
├── mcp_servers/                     # 🛠️ 工具实现（子进程隔离，9 个工具）
│   ├── meta_tools.py                # 元工具：run_shell / python_execute / call_api
│   └── efficiency_tools.py          # 提效工具：fs_read/write/append/list、finish_task、get_current_date
├── script/                          # ⚡ 启动脚本（install / start / stop）
├── skills/                          # 🛡️ 种子技能库（frontmatter 注入 system prompt；复制到 workspace 供 fs_read）
│   ├── github/ / log_compressor/ / skill_creator/
├── UI/                              # 💻 Streamlit 微前端
│   ├── ui_components/               # chat_ui / session_ui / file_upload_ui / artifacts_ui / trace_ui
│   └── ui_registry.py
├── workspace/                       # 🌟 Agent 数据根
│   ├── .runtime/                    # 🔒 运行时状态（模型不可见；git/docker 忽略）
│   │   └── state.db                 # SQLite: sessions / messages / traces
│   ├── memory/                      # 🧠 模型可读写的记忆区
│   │   ├── user/ / agent/{skills,lessons,memories}/ / resources/ / daily_logs/
│   │   ├── index.md
│   │   ├── sandbox_policy.json      # 命令/域名/方法扩展（模型可写热刷新）
│   │   └── mcp_registry.json        # 外部 MCP 插件注册表（模型可写热刷新）
│   └── outputs/                     # 产出区
├── app.py / api_server.py / cli.py
├── Dockerfile / .dockerignore / README.md / requirements.txt
```

---

## 🧠 架构深度解析

### 1. 三层解耦：Definition / Provider / Consumer
* **Definition（`core/definitions/`）**：Protocol 契约（`@runtime_checkable`），声明服务键接口。核心只依赖 Protocol。
* **Provider（`plugins/native_plugins/` + `plugins/external_plugins/`）**：实现类继承 Protocol，`@service(key)` 注册；`override=True` 可覆盖。
* **Consumer（`core/`）**：`get(key, expect=Protocol)` 懒加载 + 运行时 `isinstance` 校验，不满足 log warning。

### 2. 双轨制核心机制：服务与钩子
* **服务**：`@service("xxx")` 注册工厂，`get()` 懒加载单例。如 `system.paths`/`llm.provider`/`tool.provider`/`mcp.client`/`system.sandbox`/`system.tokenizer`/`graph.builder`/`context.compressor`/`system.profile`。
* **钩子**：`@hook(Events.BEFORE_TOOL)` 挂载，`trigger_hook(event, ..., collect=, fail_closed=)` 触发。拦截语义（`collect=False`）用于 `before_tool` 沙箱；通知语义（`collect=True`）用于 `after_tool`/`on_tool_error`。`before_llm` 用于上下文压缩（副作用改 `state["messages"]`，返回 None 不拦截）。

### 3. 彻底的前后端分离
* **AgentEngine (`core/engine.py`)**：`chat()` + `stream_trace()`；`_parse_event` 统一解析；`_build_inputs` 恢复注入；事件常量 `core/events.py`。
* **Streamlit UI**：`ui_registry` 装配；模块级长期 event loop；会话切换/重命名/删除。
* **FastAPI**：`/chat`、`/chat/stream` SSE（`format_sse` 统一 JSON）；`lifespan` 做 bootstrap。
* **CLI**：不依赖 Streamlit；模块级 event loop；交互式懒创建会话。

### 4. 上下文与安全
* **原生 tool 序列 + 原子块截断**：`_select_native` 原子块保留/丢弃 + `_block_is_valid` 闭合校验防 API 400。
* **沙箱分层**：路径权限（`permissions.json`：`workspace`/`read_ext`/`full` + `extra_allowed_paths`）、命令白名单（`sandbox_policy.json`）、域名/方法白名单、SSL 校验、AST 检查、运行时 open/sqlite3 包装、`.runtime` 隔离、`config/` 模型不可达。
* **防死循环**：`MAX_AGENT_STEPS` 软上限、`recursion_limit` 硬上限、`tool_output_limit` 截断、**结构指纹重复检测**（连续 3 次同指纹拦截）。
* **压缩**：规则层确定性压缩（1M 窗口 × 0.5 触发，Profile 预算动态覆盖）。
* **断线兜底**：`stream_trace` `try/finally` 幂等保存。

### 5. 文件即记忆 & 渐进式披露
* `memory/index.md` 总索引注入系统提示（截断 1000 字符）。
* 种子技能目录稳定注入（`SkillRouter` 扫 `skills/` frontmatter）；运行时技能不进 system prompt，`skill_prompt` footer 引导模型按需 `fs_list`/`fs_read`。
* 策略文件（`sandbox_policy.json`、`mcp_registry.json`）在 `memory/` 下，模型可 `fs_write` 改热生效；`config/` 下（`models.json`/`permissions.json`/`profiles.json`）模型不可写。

### 6. 运行时状态 SQLite（`.runtime/state.db`）
* `sessions` / `messages` / `traces` 三表 + 统计；与 `memory/` 严格隔离；跨进程续聊靠 `_build_inputs` 恢复注入。

---

## ⚙️ 进阶配置

### 环境变量
| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填，云端主脑认证 |
| `USE_CLOUD_MODEL` | `true`（默认）云端 DeepSeek；`false` 本地 Ollama |
| `AGENT_MODEL` | 选填，默认模型名；空则模型注册表第一个（Profile `model` 可覆盖） |
| `AGENT_BASE_DIR` / `AGENT_WORKSPACE_DIR` | 选填，项目根 / 工作区路径 |
| `AGENT_TIME_LIMIT` | 选填，工具/命令超时秒（默认 120） |
| `AGENT_MAX_STEPS` | 选填，Agent 软步数上限（默认 25） |
| `AGENT_SENSITIVE_KEYS` | 选填，子进程 env 脱敏清单 |
| `AGENT_INSECURE_SSL` | 选填，`call_api` 关 SSL 校验（默认关） |
| `AGENT_COMPRESS_SOFT_LIMIT` / `HARD_LIMIT` | 选填，覆盖压缩触发阈值（默认按模型 `context_window`×0.5/×0.75） |
| `AGENT_COMPRESS_KEEP_ROUNDS` | 选填，压缩保护区保留最近 N 轮（默认 3） |
| `GITHUB_TOKEN` / `WEATHER_API_KEY` | 选填，`call_api` 自动注入 Authorization |

### 模型配置（`config/models.json`，可选）
```json
{
  "my-gpt": {
    "provider": "openai_compat",
    "model": "gpt-4o-mini",
    "base_url": "https://api.openai.com/v1",
    "api_key_env": "OPENAI_API_KEY",
    "context_window": 128000
  }
}
```
> `models.json` 进程启动时加载一次，改动需重启；`context_window` 用于上下文压缩阈值计算（缺省 fallback 65536）。

### 路径权限（`config/permissions.json`，模型不可写）
```json
{
  "path_mode": "read_ext",
  "extra_allowed_paths": [
    {"path": "D:/projects/myapp", "mode": "read"},
    {"path": "D:/temp/agent_out", "mode": "write"}
  ]
}
```
- `path_mode`: `workspace`（仅工作区）/ `read_ext`（工作区 + 外部只读）/ `full`（按 `extra_allowed_paths` 各条 mode）
- `extra_allowed_paths[].mode`: `read`（只读）/ `write`（读写）
- `.runtime` 始终拦截；`config/` 在 workspace 外，模型够不到

### 多 Agent Profile（`config/profiles.json`，模型不可写）
```json
{
  "default": "coder-normal",
  "profiles": {
    "chat-strict": {
      "description": "纯对话：只读工具",
      "model": null,
      "allowed_tools": ["fs_read", "fs_list", "get_current_date", "finish_task"],
      "blocked_tools": ["run_shell", "python_execute", "fs_write", "fs_append", "call_api"],
      "path_mode": "workspace",
      "system_prompt_extra": "当前处于 strict 模式：只能读取信息，不能修改文件或执行命令。",
      "history_token_budget": 4000
    },
    "coder-normal": {
      "description": "默认：全工具",
      "model": null, "allowed_tools": null, "blocked_tools": [],
      "path_mode": null, "system_prompt_extra": "", "history_token_budget": null
    }
  }
}
```
- `allowed_tools`: `null` 不限制；非空白名单；`blocked_tools` 黑名单优先
- `path_mode`: `null` 用全局 `permissions.json`；非空覆盖
- `history_token_budget`: `null` 用模型窗口；非空覆盖压缩 soft（hard = 1.5×）
- 切换：`get("system.profile").switch("chat-strict")`（全局生效，切后立即生效，不用重启）

### 运行后端 API 模式
```bash
python api_server.py
# http://127.0.0.1:8080/docs
```
接口：`POST /chat`（非流式）、`POST /chat/stream`（SSE）。

**SSE 事件协议**（所有 `data` 为 JSON 字符串）：
| event | data |
|---|---|
| `tool_call` | `{"name","args","time","desc"}` |
| `tool_result` | `{"preview","time","desc"}` |
| `text_done` | `{"time","desc"}` |
| `meta` | `{"status","traces"}` |
| `message` | `{"text"}` |
| `end` | `{"status":"done"}` |
| `error` | `{"error"}` |

### 扩展能力（模型自改，热生效）
- **扩命令/域名/方法白名单**：编辑 `workspace/memory/sandbox_policy.json`：
  ```json
  {"extra_allowed_commands": ["ffmpeg"], "extra_allowed_domains": ["api.example.com"], "extra_allowed_methods": ["POST"]}
  ```
- **装外部 MCP 插件**：编辑 `workspace/memory/mcp_registry.json`
- **扩展技能**：在 `workspace/memory/agent/skills/<name>/SKILL.md` 写 frontmatter + SOP

---

## 🗺️ 下一步演进规划 (Roadmap to V5.0)
1. **API 补全 + 前端**：会话 CRUD / 工具列表 / Profile 列表与切换 / 审批接口；基于 FastAPI 的 Web 前端（Vue/React）。
2. **审批流**：`pending_approvals` 表 + UI/CLI 确认（越权路径/操作先申请，用户确认后写入 `permissions.json` 或一次性 token）。
3. **梦境调度器**：独立进程 + 定时反思 `daily_logs` 折叠记忆。
4. **真持久化 Checkpointer**：`AsyncSqliteSaver`（`requirements.txt` 已预留）恢复工具级图状态。
5. **结构化记忆检索**：记忆库文件数 > 100 时引入标签索引。
6. **桌面打包**：PyInstaller/Nuitka（`paths.py` 已预留 `sys.frozen`）。

---

## 🤝 贡献与反馈
欢迎提交 Issue 或 Pull Request。如果你觉得这个项目有意思，请点一个 ⭐ Star！