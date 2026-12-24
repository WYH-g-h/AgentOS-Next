```markdown
# 🤖 AgentOS-Next: 极简微内核个人 AI Agent 操作系统

AgentOS-Next 是一个基于 **LangGraph + MCP (Model Context Protocol) + 多模型路由** 构建的个人 AI Agent 操作系统。

项目坚持 **“极简原语 + 文件即记忆 (File as State)”** 哲学：微内核做服务/钩子/工具发现，原生 tool 序列驱动图执行，沙箱兜底安全，记忆与策略落成可编辑文件并热刷新；**运行时状态（会话/轨迹/统计）落 SQLite**，与模型可读写的 `memory/` 严格隔离；**路径权限分级**（`config/permissions.json`）与**多 Agent Profile**（`config/profiles.json`）支撑不同场景。

---

## 🛠️ 快速开始 (Quick Start)

### 方式一：本地一键部署（推荐开发者）
1. `git clone https://github.com/WYH-g-h/AgentOS-Next.git`
2. 进入 `script` 目录：
   - **Windows**：双击 `install.bat`
   - **Mac/Linux**：`chmod +x install.sh && ./install.sh`
3. 浏览器自动打开 `http://localhost:8501`。需 Python 3.12+，并配置 `DEEPSEEK_API_KEY`。

### 方式二：Docker
1. `docker build -t agent-os .`
2. 启动 UI（挂载本地工作区）：
   ```bash
   # Windows PowerShell
   docker run -d -p 8501:8501 -v "${PWD}/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os
   # Mac/Linux
   docker run -d -p 8501:8501 -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os
   ```
3. 启动独立 API 服务：
   ```bash
   docker run -d -p 8080:8080 -w /app -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os python api_server.py
   ```
4. Windows：`script/start.bat` 启动，`script/stop.bat` 清理。

### 方式三：CLI
```bash
python cli.py "你好"                  # 一次性对话
python cli.py                         # 交互式 REPL（首次提问才创建会话）
python cli.py --session <id> "..."    # 指定会话续聊
```

---

## ✨ 核心特性

1. **后端微内核**：`core/registry.py` 提供 `@service` / `@hook` / `@tool` 装饰器 + `scan_and_load` 扫描；依赖注入、懒加载单例、幂等扫描；全局状态挂 `sys.modules["core._registry_state"]`。
2. **契约层 (Definitions)**：`core/definitions/` 定义 `@runtime_checkable` Protocol（`llm_provider`/`sandbox`/`workspace`/`memory_store`/`tokenizer`/`tool_provider`/`mcp_client`/`prompt_provider`/`skill_router`/`env_provider`/`paths`/`context_compressor`/`profile`）。Consumer 用 `get(key, expect=Protocol)` 运行时校验，Provider 继承对应 Protocol。
3. **原生实现插件化**：实现类（`LocalFileWorkspace`/`LocalSandbox`/`MemoryStore`/`RuntimeDB`/`Tokenizer`/`EnvProvider`/`PromptProvider`/`SkillRouter`/`LLMProvider`/`ContextCompressor`/`ProfileProvider`）在 `plugins/native_plugins/native/`，`@service` 注册；`plugins/external_plugins/` 可 `override=True` 覆盖。
4. **事件钩子**：`@hook` 挂载 `before_llm`/`after_llm`/`before_tool`/`after_tool`/`on_tool_error`；拦截型（`collect=False`）+ 通知型（`collect=True`）；`before_tool` 支持 `fail_closed=True`。核心钩子：`native_hooks.py`（沙箱 + 凭证注入）、`context_hooks.py`（`before_llm` 上下文压缩）；外部适配：`external_hooks.py`（Blender cwd 注入 / 外部工具路径改写）。
5. **统一启动 + 三入口**：`core/bootstrap.py` 的 `bootstrap()` 统一 `scan_and_load` + `workspace.init_environment()` + 构造 `AgentEngine`；`app.py`（Streamlit）、`api_server.py`（FastAPI，`lifespan` bootstrap）、`cli.py`（CLI）共用。`paths.py` 预留 `sys.frozen`。
6. **多模型路由**：`core/native/llm_models.py` 注册表（内置 + `config/models.json` 覆盖；含 `context_window`）+ `LLMProvider`（按名构造 `ChatOpenAI`/`ChatOllama`；**每次新建不缓存**，避免 httpx AsyncClient 绑旧 loop）。`AGENT_MODEL` 指定默认；Profile 的 `model` 可覆盖。
7. **原生 tool 序列 + 闭合校验**：直发原生 `AIMessage(tool_calls)` + `ToolMessage`；`_select_native` 原子块截断 + `_block_is_valid` 闭合校验防 API 400。`save_session_history` 按 `(user, assistant)` 轮次成对裁剪，**只保留最终回答**。
8. **工具分层**：
   - `mcp_servers/meta_tools.py`（元工具）：`run_shell`、`python_execute`、`call_api`
   - `mcp_servers/efficiency_tools.py`（提效工具）：`fs_read`/`fs_write`/`fs_append`/`fs_list`、`finish_task`、`get_current_date`
   - `python_execute` 支持 `is_background`；`run_shell` 智能解码（修 Windows GBK 乱码）+ 输出过滤 `.runtime`
9. **沙箱兜底 + 路径权限分级**：
   - `config/permissions.json`（模型不可写）：`path_mode`（`workspace`/`read_ext`/`full`）+ `extra_allowed_paths`（`{path, mode}`）
   - `fs_*`：`confine` 转绝对路径 → `check_path` → 改写 args 传子进程
   - `run_shell`：命令黑名单 + 白名单 + 子命令 deny + 重定向禁工作区外 + **路径 token（shlex）按命令语义判 read/write 走 `check_path`** + 后台进程清理 + 输出过滤
   - `python_execute`：AST 检查 + 放行时注入运行时 `open`/`sqlite3.connect` 包装
   - `call_api`：默认 GET/HEAD/OPTIONS（写方法由 `extra_allowed_methods` 解锁）+ 内网禁令 + 域名白名单 + SSL 校验；`HTTPError`/`URLError` 字符串返回
   - `fs_list` 过滤点开头目录；`memory/sandbox_policy.json` 只增不减（模型可写热刷新）
10. **工具链热刷新 + 重复检测**：`get_tools()` 异步刷新外部插件 + 合并本地；`get_tools_cached()` 供 `tools_node`。`tools_node` 并行调度 + **结构指纹重复检测**（`call_api` 按 method+host+path；`fs_*` 按路径；`run_shell` 按首段；`python_execute` 按 code 前 200 字符 md5；连续 3 次拦截）。
11. **文件即记忆**：`workspace/memory/` 分区（`user/`、`agent/{skills,lessons,memories}/`、`resources/`、`daily_logs/`）；`index.md` 总索引注入提示。种子技能目录稳定注入；运行时技能按需 `fs_list`/`fs_read` 发现。
12. **上下文压缩（规则层）**：`context.compressor` + `before_llm` 钩子（改 `state["messages"]` 视图，不动图状态）。分类打标 → 保护区（最近 N 轮 + 最后 K 块）→ 高优先级保留 → 低优先级摘要（不落盘）→ 按原子块激进丢弃。阈值按模型 `context_window` × 0.5 / × 0.75；Profile `history_token_budget` 动态覆盖。
13. **多 Agent Profile**：`config/profiles.json`；`system.profile` 服务（热加载 + `switch`）。五接点：模型/工具/沙箱 `path_mode`/提示词/压缩预算。
14. **LLM 重试 + 实时流式**：`_ainvoke_with_retry` 指数退避；`stream_trace` yield `tool_call`/`tool_result`/`text_done`/`meta`/`text`；断开 `finally` 幂等保存。SSE 事件 data 统一 JSON。
15. **运行时状态 SQLite**：`workspace/.runtime/state.db`（`sessions`/`messages`/`traces` + 统计）；`.runtime` 对模型完全不可见；跨进程续聊靠 `_build_inputs` 恢复注入。
16. **会话管理**：Streamlit 侧边栏列表带统计、切换/重命名/删除；CLI 懒创建会话。
17. **身份声明**：系统提示明确通用助手身份；技能是 SOP 不是身份。

---

## 📂 核心目录架构

```text
AgentOS-Next/
├── assets/                          # tiktoken 离线词典
├── config/                          # 全局配置（模型不可写）
│   ├── models.json / permissions.json / profiles.json
├── core/
│   ├── definitions/                 # Protocol 契约
│   ├── mcp_engine/                  # mcp_client / mcp_server / local_tool_adapter / external_tool_loader / mcp_host
│   ├── native/                      # paths / config / llm_models / context_manager / graph_builder
│   ├── bootstrap.py / engine.py / events.py / registry.py / logger.py
├── plugins/
│   ├── native_plugins/
│   │   ├── native/                  # 实现类（workspace/sandbox/memory_store/runtime_db/tokenizer/env_provider/prompt_provider/skill_router/llm_provider/context_compressor/profile_provider）
│   │   ├── native_plugins.py        # 服务注册
│   │   ├── native_hooks.py          # 核心 before_tool（沙箱 + 凭证注入）
│   │   └── context_hooks.py         # before_llm 压缩钩子
│   └── external_plugins/
│       └── external_hooks.py        # blender_cwd_fix + external_tool_path_fix
├── mcp_servers/
│   ├── meta_tools.py                # 元工具
│   └── efficiency_tools.py          # 提效工具
├── script/                          # install / start / stop
├── skills/                          # 种子技能库
├── UI/                              # Streamlit 微前端（chat_ui / session_ui / file_upload_ui / artifacts_ui / trace_ui / ui_registry）
├── workspace/
│   ├── .runtime/state.db            # SQLite 运行时状态（模型不可见）
│   ├── memory/                      # 模型可读写记忆区
│   └── outputs/
├── app.py / api_server.py / cli.py
├── Dockerfile / .dockerignore / README.md / requirements.txt
```

---

## 🧠 架构深度解析

### 1. 三层解耦
* Definition（Protocol）→ Provider（`@service` 实现）→ Consumer（`get(key, expect=Protocol)`）。
* 换实现（远端沙箱 / S3 workspace / 其他 LLM）只写新插件，核心不动。

### 2. 服务与钩子
* 服务：`system.paths`/`llm.provider`/`tool.provider`/`mcp.client`/`system.sandbox`/`system.tokenizer`/`graph.builder`/`context.compressor`/`system.profile`/`system.runtime_db`。
* 钩子：`before_tool` 拦截（沙箱）；`before_llm` 压缩（副作用改 messages）。

### 3. 前后端分离
* `AgentEngine`：`chat` / `stream_trace` / `_parse_event` / `_build_inputs`。
* Streamlit：`ui_registry` 装配；模块级 event loop。
* FastAPI：`/chat`、`/chat/stream` SSE；`lifespan` bootstrap。
* CLI：交互式懒创建会话；长期 event loop。

### 4. 上下文与安全
* 原生 tool 序列 + 原子块截断 + 闭合校验。
* 沙箱：路径权限分级 + 命令/域名/方法白名单 + AST + 运行时 open/sqlite3 包装 + `.runtime` 隔离。
* 防死循环：`MAX_AGENT_STEPS` + `recursion_limit` + `tool_output_limit` + 结构指纹重复检测。
* 压缩：规则层（模型窗口/Profile 预算触发）。
* 断线兜底：`finally` 幂等保存。

### 5. 文件即记忆
* `index.md` 注入；种子技能稳定注入；运行时技能按需发现。
* `memory/` 模型可写；`config/` 模型不可写；`sandbox_policy.json`/`mcp_registry.json` 可写热刷新。

### 6. 运行时状态 SQLite
* `sessions`/`messages`/`traces` + 统计；与 `memory/` 隔离；跨进程续聊恢复注入。

---

## ⚙️ 进阶配置

### 环境变量
| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填，云端认证 |
| `USE_CLOUD_MODEL` | `true`（默认）云端；`false` 本地 Ollama |
| `AGENT_MODEL` | 默认模型名（Profile `model` 可覆盖） |
| `AGENT_BASE_DIR` / `AGENT_WORKSPACE_DIR` | 项目根 / 工作区路径 |
| `AGENT_TIME_LIMIT` | 工具/命令超时秒（默认 120） |
| `AGENT_MAX_STEPS` | Agent 软步数上限（默认 25） |
| `AGENT_SENSITIVE_KEYS` | 子进程 env 脱敏清单 |
| `AGENT_INSECURE_SSL` | `call_api` 关 SSL 校验（默认关） |
| `AGENT_COMPRESS_SOFT_LIMIT` / `HARD_LIMIT` | 覆盖压缩阈值 |
| `AGENT_COMPRESS_KEEP_ROUNDS` | 压缩保护区保留最近 N 轮（默认 3） |
| `GITHUB_TOKEN` / `WEATHER_API_KEY` | `call_api` 自动注入 Authorization |

### 模型配置 `config/models.json`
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
> 启动时加载一次，改动需重启；`context_window` 用于压缩阈值（缺省 fallback 65536）。

### 路径权限 `config/permissions.json`
```json
{
  "path_mode": "read_ext",
  "extra_allowed_paths": [
    {"path": "D:/projects/myapp", "mode": "read"},
    {"path": "D:/temp/agent_out", "mode": "write"}
  ]
}
```
- `path_mode`: `workspace` / `read_ext` / `full`
- `extra_allowed_paths[].mode`: `read` / `write`
- `.runtime` 始终拦截；`config/` 在 workspace 外，模型够不到
- 模型不可写；mtime 热刷新

### 多 Agent Profile `config/profiles.json`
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
- `path_mode`: `null` 用全局；非空覆盖
- `history_token_budget`: `null` 用模型窗口；非空覆盖压缩 soft（hard = 1.5×）
- 切换：`get("system.profile").switch("chat-strict")`（全局生效，立即生效）

### 运行后端 API 模式
```bash
python api_server.py
# http://127.0.0.1:8080/docs
```
接口：
- `GET /health`（profile + tools_count）
- `GET /models`（模型列表 + 当前）
- `GET /profiles` / `POST /profiles/switch`
- `GET /tools`（当前 profile 过滤后的工具）
- `GET /sessions` / `POST /sessions` / `DELETE /sessions/{id}` / `PATCH /sessions/{id}`
- `GET /sessions/{id}/messages` / `GET /sessions/{id}/traces`
- `POST /chat`（非流式）/ `POST /chat/stream`（SSE）

**SSE 事件协议**（`data` 均为 JSON 字符串）：
| event | data |
|---|---|
| `tool_call` | `{"name","args","time","desc"}` |
| `tool_result` | `{"preview","time","desc"}` |
| `text_done` | `{"time","desc"}` |
| `meta` | `{"status","traces"}` |
| `message` | `{"text"}` |
| `end` | `{"status":"done"}` |
| `error` | `{"error"}` |

> 无鉴权（本地/内网）；暴露公网前需加 token。

### 扩展能力（模型自改，热生效）
- **扩命令/域名/方法白名单**：编辑 `workspace/memory/sandbox_policy.json`
  ```json
  {"extra_allowed_commands": ["ffmpeg"], "extra_allowed_domains": ["api.example.com"], "extra_allowed_methods": ["POST"]}
  ```
- **装外部 MCP 插件**：编辑 `workspace/memory/mcp_registry.json`
- **扩展技能**：在 `workspace/memory/agent/skills/<name>/SKILL.md` 写 frontmatter + SOP

---

## 🗺️ 下一步演进规划 (Roadmap to V5.0)
1. **Web 前端**：基于现有 FastAPI 接口（会话/Profile/工具/对话 SSE）做 Vue/React 前端。
2. **审批流（可选）**：越权路径/操作先写 `approvals` 表，UI/CLI 确认后写入 `permissions.json` 或一次性 token。
3. **梦境调度器**：独立进程 + 定时反思 `daily_logs` 折叠记忆。
4. **真持久化 Checkpointer**：`AsyncSqliteSaver`（`requirements.txt` 已预留）恢复工具级图状态。
5. **结构化记忆检索**：记忆库文件数 > 100 时引入标签索引。
6. **多 Agent 协作 / 桌面打包**：消息总线 + 子 Agent；PyInstaller/Nuitka（`paths.py` 已预留 `sys.frozen`）。

---

## 🤝 贡献与反馈
欢迎提交 Issue 或 Pull Request。如果你觉得这个项目有意思，请点一个 ⭐ Star！