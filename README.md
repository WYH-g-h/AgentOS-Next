# 🤖 AgentOS-Next: 极简微内核个人 AI Agent 操作系统

AgentOS-Next 是一个基于 **LangGraph + MCP (Model Context Protocol) + 多模型路由** 构建的个人 AI Agent 操作系统。

项目坚持 **“极简原语 + 文件即记忆 (File as State)”** 哲学：**内核（`core/`）完全独立、无状态、模块间相互无依赖**，只通过服务键契约（`get(keys.XXX)`）协作；一切具体实现/配置/工具/入口都是**扩展（`extensions/`）与入口（`entrypoints/`）**，按需组合——内核裸跑可构造 Runtime，装 `extensions.native` 可对话，再加 `extensions.toolchain` + `extensions.tools_native` 获得工具链，再加 `extensions.external_plugins` 接入外部 MCP。沙箱兜底安全，记忆与策略落成可编辑文件并热刷新；运行时状态（会话/轨迹/统计）落 SQLite，与模型可读写的 `memory/` 严格隔离；路径权限分级（`config/permissions.json`）、多 Agent Profile（`config/profiles.json`）、能力模式（`capabilities`）与**人工审批（HITL）**支撑不同场景。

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
   docker run -d -p 8080:8080 -w /app -v "$(pwd)/workspace:/app/workspace" -e DEEPSEEK_API_KEY="sk-xxx" agent-os python entrypoints/api_server.py
   ```
4. Windows：`script/start.bat` 启动，`script/stop.bat` 清理。

### 方式三：CLI
```bash
python entrypoints/cli.py "你好"                  # 一次性对话
python entrypoints/cli.py                         # 交互式 REPL（首次提问才创建会话）
python entrypoints/cli.py --session <id> "..."    # 指定会话续聊
```
> 也可在项目根执行 `python -m entrypoints.cli ...`；`entrypoints/*.py` 顶部已加 sys.path 引导。遇到需审批的工具调用时，CLI 会交互提示 6 个审批选项（同意本次/以后都同意/不再询问/拒绝本次/以后都拒绝/不再询问）。

### 方式四：开发 / 测试
```bash
pip install -r requirements-dev.txt   # pytest / pytest-asyncio / ruff / mypy
python -m pytest tests/ -v            # 47 个测试
python -m ruff check .                # 代码风格检查
python -m mypy core                   # 类型检查（内核）
```

---

## ✨ 核心特性

1. **独立微内核（`core/`）**：`core/registry.py` 提供 `@service` / `@hook` / `@tool` 装饰器 + `scan_and_load` 扫描；依赖注入、懒加载单例、幂等扫描；全局状态挂 `sys.modules["core._registry_state"]`。内核只放机制 + 契约（`registry`/`events`/`logger`/`config`/`engine`/`graph`/`context`/`bootstrap`/`paths_util`/`definitions`），**不 import 任何扩展**（`core/registry.py` 的项目根定位走内核自带的 `core/paths_util.py`）；业务模块（`engine`/`graph`/`context`）**无实例状态、互不 import**，只通过 `get(keys.XXX)` 协作。
2. **契约层 (Definitions)**：`core/definitions/` 定义 `@runtime_checkable` Protocol（`llm_provider`/`sandbox`/`workspace`/`memory_store`/`tokenizer`/`tool_provider`/`mcp_client`/`prompt_provider`/`skill_router`/`env_provider`/`paths`/`context_compressor`/`profile`）+ **服务键常量 `keys.py`**。Consumer 用 `get(key, expect=Protocol)` 运行时校验，Provider 继承对应 Protocol。契约带**语义 docstring**（如 `MemoryStoreProtocol` 声明 `load_session_history` 返回「只含 user/assistant 最终回答」的对话骨架、`save_session_history` 按预算成对裁剪）。
3. **内核无状态 + 扩展降级**：`AgentEngine` 不持 `graph`/`memory_store`，每次 `get()` 现拿；无 `memory.store` 不持久化/不恢复历史；无 `tool.provider` 纯聊天不绑工具；无 `context.packer` 原样 messages；无 `tokenizer` 按字符估；无 `system.prompt_provider` 用内置最小提示。内核默认注册 `graph.builder`/`context.packer`（可被扩展覆盖）。`bootstrap(packages=())` 裸跑可构造 `Runtime`（仅 engine），且裸跑后 `sys.modules` 零 `extensions.*`。
4. **实现插件化（`extensions/`）**：
   - `extensions/native/`：路径/配置/模型注册表/令牌/凭证/LLM/workspace/记忆/运行时 DB/沙箱/提示词/技能路由/压缩器/Profile/审批管理 + `services.py`（`@service` 工厂）+ `hooks.py`（`before_tool` 沙箱/审批/凭证 + `after_tool` 消费 once + `before_llm` 压缩）
   - `extensions/toolchain/`：MCP 通信底座 + 工具提供者（`mcp_client`/`mcp_server`/`mcp_host`/`local_tool_adapter`/`external_tool_loader`/`services.py`）
   - `extensions/tools_native/`：内置工具实现（`meta_tools.py` + `efficiency_tools.py`，子进程 `scan_and_load("extensions.tools_native")`）
   - `extensions/external_plugins/`：外部 MCP 适配钩子（`hooks.py`：`blender_cwd_fix` + `external_tool_path_fix`）
5. **事件钩子**：`@hook` 挂载 `before_llm`/`after_llm`/`before_tool`/`after_tool`/`on_tool_error`；拦截型（`collect=False`）+ 通知型（`collect=True`）；`before_tool` 支持 `fail_closed=True`。**审批/权限全部收口到 hook**（`hooks.py` 的 `before_tool` 做沙箱+审批判定、`after_tool` 消费 once）；内核只留通用 `trigger_hook` + `interrupt`，**不 import 扩展**。
6. **统一启动 + 三入口**：`core/bootstrap.py` 的 `bootstrap(packages=())` 做 `scan_and_load(packages)` + 补内核默认服务 + 构造 `Runtime`；入口显式传 `PACKAGES` 决定组合：`entrypoints/streamlit_app.py`、`entrypoints/api_server.py`（FastAPI，`lifespan` bootstrap，`uvicorn` 模块路径 `entrypoints.api_server:app`）、`entrypoints/cli.py`。`paths.py` 预留 `sys.frozen`。
7. **多模型路由（热刷新 + 收口）**：`extensions/native/system/llm_models.py` 注册表（内置 + `config/models.json` 覆盖/追加；含 `context_window`），`get_models()` 按 `models.json` mtime **热刷新**（改动不重启生效）；`LLMProvider`（按名构造 `ChatOpenAI`/`ChatOllama`；**每次新建不缓存**，避免 httpx AsyncClient 绑旧 loop；`list_detail()` 暴露模型详情；`current_name()` 公开当前模型名）。优先级 `AGENT_MODEL` env > Profile `model` > MODELS 首项，由统一配置层 `resolve_config()` 计算；`context_window` 由 `resolve_config()` 按当前模型查出。**本地（Ollama）/云端（OpenAI 兼容）都走 HTTP**。
8. **原生 tool 序列 + 闭合校验**：直发原生 `AIMessage(tool_calls)` + `ToolMessage`；`_select_native` 原子块截断 + `_block_is_valid` 闭合校验防 API 400。`save_session_history` 按 `(user, assistant)` 轮次成对裁剪，**只保留最终回答**；`save_execution_trace` 保留完整轨迹（含 `tool_calls`/`ToolMessage`），两者语义隔离。**记忆策略与存储分离**：`MemoryPolicy`（`extensions/native/memory/memory_policy.py`）负责成对裁剪/只留最终回答/预算/统计，`MemoryStore` 只负责存取（换存储实现不改策略）。
9. **工具分层**：
   - `extensions/tools_native/meta_tools.py`（元工具）：`run_shell`、`python_execute`、`call_api`
   - `extensions/tools_native/efficiency_tools.py`（提效工具）：`fs_read`/`fs_write`/`fs_append`/`fs_list`、`finish_task`、`get_current_date`
   - `python_execute` 支持 `is_background`；`run_shell` 智能解码（修 Windows GBK 乱码）+ 输出过滤 `.runtime`
10. **沙箱兜底 + 路径权限分级（三档）**：
    - `config/permissions.json`（模型不可写）：`path_mode` + `extra_allowed_paths`（`{path, mode}`）
    - **`path_mode` 三档**：`workspace`（工作区内放权：workspace 内读写，外部不可）/ `readonly`（全局只读：外部可读、写仅 workspace）/ `full`（完全放开）；另有 `read_ext`（白名单只读，更严格）
    - `fs_*`：`confine` 转绝对路径 → `check_path` → 改写 args 传子进程
    - `run_shell`：命令黑名单 + 白名单 + 子命令 deny + 重定向禁工作区外 + **路径 token（shlex）按命令语义判 read/write 走 `check_path`** + 后台进程清理 + 输出过滤 + `start *.html` 穿越校验
    - `python_execute`：AST 检查 + **无条件注入**运行时 `open`/`sqlite3.connect` 包装（guard 带 `_agent_guarded` 幂等标记；不信任 code 里的 marker，模型伪造 marker 也无法跳过注入）+ 运行时 guard 用 `_effective_path_mode()`（profile 覆盖后的有效值）
    - `call_api`：默认 GET/HEAD/OPTIONS（写方法由 `extra_allowed_methods` 解锁）+ **SSRF 防护（DNS 解析后 `ipaddress` 判定私网/回环/链路本地/保留/组播/`0.0.0.0`，含 IPv6 `[::1]` 与云元数据 `169.254.169.254`）** + 域名白名单 + SSL 校验；`HTTPError`/`URLError` 字符串返回
    - `fs_list` 过滤点开头目录；`memory/sandbox_policy.json` 只增不减（模型可写热刷新）
    - 沙箱总入口 `confine` 按工具分发到 `_confine_run_shell`/`_confine_python`/`_confine_api`/`_confine_fs`（拆方法，高内聚）
11. **工具链热刷新 + 重复检测 + 异步化**：`get_tools()` 异步刷新外部插件 + 合并本地；`get_tools_cached()` 供 `tools_node`。`tools_node` 并行调度 + **结构指纹重复检测**（`call_api` 按 method+host+path；`fs_*` 按路径；`run_shell` 按首段；`python_execute` 按 code 前 200 字符 md5；连续 3 次拦截）。**重复检测 / 终止工具（`finish_task`）/ finish summary 语义由 `ToolProvider.repeat_signature`/`is_terminal_tool`/`extract_finish_summary` 契约提供**，内核 `graph.py`/`engine.py` 只调契约方法 + 默认回退，不硬编码扩展工具名。MCP 通信经 `asyncio.to_thread` **异步化**（event loop 不阻塞）；超时**延迟重启**（`_pipe_dirty` 标记，下次请求前才 `_recover`，不立即杀子进程）；外部 MCP 连接超时 `AGENT_EXTERNAL_MCP_TIMEOUT`（默认 10s）。
12. **文件即记忆**：`workspace/memory/` 分区（`user/`、`agent/{skills,lessons,memories}/`、`resources/`、`daily_logs/`）；`index.md` 总索引注入提示。种子技能目录稳定注入（`SkillRouter` 扫 `skills/` frontmatter）；运行时技能不进 system prompt，靠 `skill_prompt` footer 引导按需 `fs_list`/`fs_read`。
13. **上下文压缩（规则层）**：`context.compressor` + `before_llm` 钩子（改 `state["messages"]` 视图，不动图状态）。分类打标 → 保护区（最近 N 轮 + 最后 K 块）→ 高优先级保留 → 低优先级摘要（不落盘）→ 按原子块激进丢弃。阈值按模型 `context_window` × 0.5 / × 0.75；Profile `history_token_budget` 动态覆盖（`_current_limits()` 每次读 `get_config()`，切 profile 立即生效）。`ContextManager` 的预算也每次 `pack_for_agent` 现读 `get_config()`（不再 `__init__` 快照，切 profile 立即生效）。
14. **多 Agent Profile + 能力模式（5 种）+ 专家模式**：`config/profiles.json`；`system.profile` 服务（热加载 + `switch`）。五接点：模型/工具/沙箱 `path_mode`/提示词/压缩预算，统一由 `resolve_config()` 解析。
    - **`capabilities`（模式开关）**：`{tools, skills, memory}` 三个布尔 → 组合成 5 种模式：`chat-strict`（`tools=false` 仅聊天）/ `coder-normal`（全 true 带工具+技能+记忆）/ 专家 `coding`（编码）/ `modeling`（建模，Blender）/ `multimodal`（多模态生图生视频剪辑）
    - `capabilities.tools=false` → `mcp_host` 不绑任何工具；`capabilities.skills=false` → `PromptProvider` 跳过技能 prompt；`capabilities.memory=false` → 跳过 `index.md` 注入
    - 切 profile = 切模式（`resolve_config()` 动态 + `mcp_host`/`PromptProvider` 过滤立即生效）
15. **LLM 重试 + 实时流式 + reasoning 契约**：`_ainvoke_with_retry` 指数退避，**按异常类型优先判断可重试**（`httpx.TimeoutException`/`ConnectError`、`openai.APITimeoutError`/`APIConnectionError`/`RateLimitError`/`InternalServerError`/`APIStatusError` 5xx）字符串匹配 fallback；`stream_trace` yield `tool_call`/`tool_result`/`text_done`/`reasoning`/`approval_required`/`meta`/`text`；断开 `finally` 幂等保存。SSE 事件 data 统一 JSON。**reasoning 提取走 `LLMProvider.extract_reasoning` 契约**（默认读 `additional_kwargs`/`response_metadata` 的 `reasoning_content`，换 provider 可覆写），内核 `engine._parse_event` 只调契约 + 默认回退。`final_response` 优先级：`finish_summary`（finish_task 的 summary）> `ai_content`（中途文本）。
16. **运行时状态 SQLite + 图状态持久化**：`workspace/.runtime/state.db`（`sessions`/`messages`/`traces`/`approvals` + 统计，开启 **WAL + busy_timeout**，读不阻塞写）；`workspace/.runtime/checkpoints.db`（**`SqliteSaver` + AsyncCompat 异步桥接** 图状态持久化，失败回退 `MemorySaver`）；`.runtime` 对模型完全不可见；跨进程续聊靠 `_build_inputs` 恢复注入。
17. **人工审批（HITL）+ interrupt 挂起-恢复**：
    - 沙箱 `confine` 拒绝 → `before_tool` 钩子查审批记忆（`ApprovalManager.is_decided` → `(decision, scope)`）→ allow 放行 / deny 拒绝 / 未决创建 `pending` + 返回 `⏳ [NEEDS_APPROVAL id=N]` 标记
    - `tools_node` 预检 `before_tool` → 收集 `NEEDS_APPROVAL` → **`interrupt(payload)`** 图挂起（`checkpoints.db` 持久化，跨进程可恢复）
    - SSE 发 `approval_required`（`{type: "approval", items: [{approval_id, tool, args, reason}]}`）+ `meta {status: interrupted}` + `end {status: interrupted}`
    - 用户审批：**6 个选项**（同意本次 `allow/once`、以后都同意 `allow/always`、不再询问同意 `allow/never_ask`、拒绝本次 `deny/once`、以后都拒绝 `deny/always`、不再询问拒绝 `deny/never_ask`）→ `POST /approvals/{id}` → `ApprovalManager.decide`（写表 + `always`/`never_ask` 写 `approvals.json`）
    - 恢复：`POST /chat/stream {session_id, resume: {"approval_id": N}}` → `Command(resume=...)` 恢复 → `tools_node` 重跑预检（`is_decided` 已 allow/deny）→ 放行/拒绝 → 模型继续
    - `once` 消费：`after_tool` 钩子（`hooks.py` 的 `approval_consume_once`，幂等 `consume_once(sig)`）——allow once 执行后消费、deny once 拦截后消费（`graph.py` 拦截/失败分支补发 `AFTER_TOOL`）；下次同 sig 再问
    - 前端：Streamlit 审批 UI（6 按钮 + 自动 resume）+ CLI 交互审批（`input()` 选 1-6）
18. **会话管理**：Streamlit 侧边栏列表带统计、切换/重命名/删除；CLI 懒创建会话。
19. **身份声明**：系统提示明确通用助手身份；技能是 SOP 不是身份。

---

## 📂 核心目录架构

```text
AgentOS-Next/
├── assets/                          # tiktoken 离线词典
├── config/                          # 全局配置（模型不可写）
│   ├── models.json / permissions.json / profiles.json
├── core/                            # 🔩 内核：纯机制 + 契约，无状态、模块间无依赖，不 import 扩展
│   ├── registry.py / events.py / logger.py
│   ├── paths_util.py                # 纯内核路径工具（find_base_dir / is_frozen），不依赖扩展
│   ├── config.py                    # 内核默认配置 + get_config()（优先 system.config，兼容 callable）
│   ├── engine.py                    # AgentEngine（无状态，每次 get 服务 + 降级；stream_trace / resume）
│   ├── graph.py                     # build_react_graph（默认图，工具语义走 ToolProvider 契约；interrupt 挂起；SqliteSaver）
│   ├── context.py                   # ContextManager（默认上下文打包，预算动态读 config）
│   ├── bootstrap.py                 # bootstrap(packages=())：scan + 默认服务 + Runtime(engine)
│   └── definitions/                 # Protocol 契约（含语义 docstring）+ keys.py（服务键常量）
├── extensions/                      # 🧩 扩展：一切具体实现/配置/工具/适配（按作用域分组）
│   ├── native/                      # 原生基础扩展（按作用域拆 5 子包）
│   │   ├── __init__.py
│   │   ├── services.py              # 集中注册（@service，含 system.config → resolve_config）
│   │   ├── hooks.py                 # 生命周期钩子（before_tool 沙箱/审批/凭证 + after_tool 消费 once + before_llm 压缩）
│   │   ├── system/                  # 【系统作用域】基础设施
│   │   │   ├── __init__.py
│   │   │   ├── paths.py / config.py / llm_models.py
│   │   │   ├── tokenizer.py / env_provider.py
│   │   │   ├── profile_provider.py
│   │   │   └── approval_manager.py  # 审批管理（pending/decide/is_decided/remember/consume_once）
│   │   ├── memory/                  # 【记忆作用域】workspace + SQLite 运行时 + MemoryStore + MemoryPolicy
│   │   │   ├── __init__.py
│   │   │   ├── workspace.py / runtime_db.py
│   │   │   ├── memory_store.py / memory_policy.py
│   │   ├── context/                 # 【上下文作用域】提示词 + 技能路由 + 压缩
│   │   │   ├── __init__.py
│   │   │   ├── prompt_provider.py / skill_router.py
│   │   │   └── context_compressor.py
│   │   ├── sandbox/                 # 【安全作用域】沙箱（confine 分发 _confine_*）
│   │   │   ├── __init__.py
│   │   │   └── sandbox.py
│   │   └── llm/                     # 【模型作用域】LLM 提供者
│   │       ├── __init__.py
│   │       └── llm_provider.py
│   ├── toolchain/                   # 【工具链作用域】MCP 底座 + ToolProvider
│   │   ├── __init__.py
│   │   ├── mcp_client.py / mcp_server.py / mcp_host.py
│   │   ├── local_tool_adapter.py / external_tool_loader.py
│   │   └── services.py              # tool.provider / tool.external_loader / toolchain.client
│   ├── tools_native/                # 【工具实现作用域】内置工具（子进程扫描）
│   │   ├── __init__.py
│   │   ├── meta_tools.py            # 元工具：run_shell / python_execute / call_api
│   │   └── efficiency_tools.py      # 提效工具：fs_read/write/append/list、finish_task、get_current_date
│   └── external_plugins/            # 【外部适配作用域】外部 MCP 适配钩子
│       ├── __init__.py
│       └── hooks.py                 # blender_cwd_fix + external_tool_path_fix
├── entrypoints/                     # 🚪 入口（显式 PACKAGES 组合扩展）
│   ├── streamlit_app.py / api_server.py / cli.py
├── script/                          # install / start / stop
├── skills/                          # 种子技能库
├── UI/                              # Streamlit 微前端（chat_ui / session_ui / file_upload_ui / artifacts_ui / trace_ui / ui_registry；chat_ui 含 6 选项审批 UI）
├── workspace/
│   ├── .runtime/state.db            # SQLite 运行时状态（模型不可见）
│   ├── .runtime/checkpoints.db      # 图状态 checkpointer（SqliteSaver）
│   ├── .runtime/approvals.json      # 审批 always/never_ask 记忆
│   ├── memory/                      # 模型可读写记忆区
│   └── outputs/
├── tests/                           # 🧪 测试（pytest，47 个：内核独立/配置解析+来源/沙箱安全/契约语义/memory/事件/压缩/工具语义）
│   ├── conftest.py
│   ├── test_kernel_independence.py
│   ├── test_config_resolution.py
│   ├── test_config_sources.py
│   ├── test_sandbox_security.py
│   ├── test_contract_semantics.py
│   ├── test_memory_store.py
│   ├── test_events.py
│   ├── test_context_compressor.py
│   └── test_graph_tool_semantics.py
├── .github/workflows/ci.yml         # CI（ruff + mypy + pytest）
├── pyproject.toml                   # ruff + mypy + pytest 配置
├── Dockerfile / .dockerignore / README.md / requirements.txt / requirements-dev.txt
```

---

## 🧠 架构深度解析

### 1. 内核 / 扩展 / 入口三层
* **内核 (`core/`)**：机制 + 契约。`registry`/`events`/`logger`/`definitions`/`paths_util` 是基础库；`engine`/`graph`/`context` 业务模块**互不 import**、无实例状态，只 `get(keys.XXX)` 拿服务；`config.get_config()` 优先 `system.config` 服务（callable 则调用现算）、缺失用内核默认。
* **扩展 (`extensions/`)**：`@service` 注册实现 + `@hook` 挂生命周期。`native`（基础能力）/ `toolchain`（MCP 底座 + ToolProvider）/ `tools_native`（内置工具）/ `external_plugins`（外部适配）。
* **入口 (`entrypoints/`)**：显式 `PACKAGES` 决定装哪些扩展 → `bootstrap(packages=PACKAGES)`。这就是「组合 harness」：内核裸跑 → +native 可对话 → +toolchain/tools_native 有工具 → +external_plugins 接 Blender 等。

### 2. 服务与钩子
* 服务键（`core/definitions/keys.py`）：`system.paths`/`system.workspace`/`system.config`/`system.tokenizer`/`system.env`/`system.sandbox`/`system.prompt_provider`/`system.profile`/`skill.router`/`memory.store`/`llm.provider`/`context.packer`/`context.compressor`/`graph.builder`/`tool.provider`/`tool.external_loader`/`toolchain.client`。
* 钩子：`before_tool` 拦截（沙箱 + 审批判定 + 凭证注入）；`after_tool` 消费 once（`approval_consume_once`）+ 通知；`before_llm` 压缩（副作用改 `state["messages"]`）；`on_tool_error` 通知。`core/registry.py` 的钩子事件名常量类为 **`HookEvents`**（保留 `Events` 别名兼容，避免与 `core/events.py` 的「引擎→UI 事件协议」混淆）。
* **可选语义契约**（内核 `getattr` 探测 + 默认回退）：`ToolProvider.repeat_signature` / `is_terminal_tool` / `extract_finish_summary`、`LLMProvider.extract_reasoning`。内核 `graph.py`/`engine.py` 不硬编码扩展工具名/provider 字段。
* **统一配置解析**：`resolve_config()` 单一入口，优先级 `env > profile > 部署文件 > 内核默认`，返回扁平 dict；`system.config` 服务返回 `resolve_config` 函数本身，`get_config()` 每次调用现算（profile 切换立即生效）。`resolve_config_with_sources()` 提供来源追踪（`{field: {value, source}}`，source ∈ env/profile/default），`GET /config` 可观测。

### 3. 前后端分离
* `AgentEngine`：`chat` / `stream_trace`（支持 `resume`）/ `resume` / `_parse_event` / `_build_inputs`。
* Streamlit：`ui_registry` 装配；模块级 event loop；`chat_ui` 含审批 UI（`approval_required` 收集 + 6 按钮 + resume）。
* FastAPI：`/chat`、`/chat/stream`（SSE，支持 `resume`）+ 会话/Profile/工具/模型/配置/审批/健康检查接口；`lifespan` bootstrap。
* CLI：交互式懒创建会话；长期 event loop；审批交互提示（`input()` 选 1-6）。

### 4. 上下文与安全
* 原生 tool 序列 + 原子块截断 + 闭合校验。
* 沙箱：路径权限分级（三档 + read_ext）+ 命令/域名/方法白名单 + AST + 运行时 open/sqlite3 包装（无条件注入 + 幂等）+ SSRF DNS 解析 IP 判定 + `.runtime` 隔离。
* 防死循环：`MAX_AGENT_STEPS` + `recursion_limit` + `tool_output_limit` + 结构指纹重复检测。
* 压缩：规则层（模型窗口 / Profile 预算触发）。
* 断线兜底：`finally` 幂等保存。

### 5. 文件即记忆
* `index.md` 注入；种子技能稳定注入；运行时技能按需发现。
* `memory/` 模型可写；`config/` 模型不可写；`sandbox_policy.json`/`mcp_registry.json` 可写热刷新。
* `MemoryPolicy` 策略与 `MemoryStore` 存储分离（换存储不改策略）。

### 6. 运行时状态 SQLite + 图状态持久化
* `state.db`：`sessions`/`messages`/`traces`/`approvals` + 统计（WAL + busy_timeout）；与 `memory/` 隔离；跨进程续聊恢复注入。
* `checkpoints.db`：`SqliteSaver`（AsyncCompat 异步桥接）图状态持久化（失败回退 `MemorySaver`）；interrupt 挂起状态跨进程可恢复。
* `approvals.json`：审批 always/never_ask 记忆（runtime_dir）。

### 7. HITL 审批链路（hook 收口 + interrupt）
* `before_tool`（`hooks.py`）：`sandbox.confine` 拒绝 → `ApprovalManager.is_decided(sig)` 返回 `(decision, scope)` → allow 放行 / deny 拒绝 / 未决 `create_pending` + `⏳ [NEEDS_APPROVAL id=N]` 标记。
* `graph.py`：`tools_node` 预检 `before_tool` → `NEEDS_APPROVAL` → `interrupt(payload)` 图挂起（不 import 扩展）；`_run_one` 拦截/执行/失败分支都 `trigger_hook(AFTER_TOOL)`。
* `engine.py`：`stream_trace` 捕获 `__interrupt__` → yield `approval_required` + `meta {status: interrupted}`；`resume` 用 `Command(resume=...)`。
* `hooks.py` 的 `approval_consume_once`（`after_tool`）：幂等 `consume_once(sig)`——allow once 执行后 / deny once 拦截后消费；下次同 sig 再问。
* API：`GET /approvals`、`POST /approvals/{id}`（`{decision, scope}`）、`/chat/stream` 带 `resume`。

---

## ⚙️ 进阶配置

### 环境变量
| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填，云端认证 |
| `USE_CLOUD_MODEL` | `true`（默认）云端；`false` 本地 Ollama（进程启动时定 `NATIVE_CONF` 模式） |
| `AGENT_MODEL` | 默认模型名（优先级 env > Profile `model` > MODELS 首项） |
| `AGENT_BASE_DIR` / `AGENT_WORKSPACE_DIR` | 项目根 / 工作区路径 |
| `AGENT_TIME_LIMIT` | 工具/命令超时秒（默认 120） |
| `AGENT_MAX_STEPS` | Agent 软步数上限（默认 25） |
| `AGENT_SENSITIVE_KEYS` | （历史）子进程 env 脱敏清单；现改为**白名单保留**（只透传 `PATH`/`PYTHONPATH`/`HOME`/`TEMP`/`SYSTEMROOT`/`AGENT_*` 等，所有 `*_API_KEY`/`*_TOKEN`/`*_SECRET` 默认不透传） |
| `AGENT_INSECURE_SSL` | `call_api` 关 SSL 校验（默认关） |
| `AGENT_COMPRESS_SOFT_LIMIT` / `HARD_LIMIT` | 覆盖压缩阈值 |
| `AGENT_COMPRESS_KEEP_ROUNDS` | 压缩保护区保留最近 N 轮（默认 3） |
| `AGENT_EXTERNAL_MCP_TIMEOUT` | 外部 MCP 连接超时秒（默认 10） |
| `AGENT_LOG_LEVEL` | 日志级别（默认 INFO；DEBUG/INFO/WARNING/ERROR） |
| `AGENT_LOG_FILE` | 日志文件路径（设了加 RotatingFileHandler，5MB 轮转保留 3 个） |
| `GITHUB_TOKEN` / `WEATHER_API_KEY` | `call_api` 自动注入 Authorization |

### 模型配置 `config/models.json`（热刷新）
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
> `get_models()` 按 `models.json` mtime **热刷新**（改动下次 `get_models()` 生效，不重启）；`context_window` 用于压缩阈值（缺省 fallback 65536）。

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
- `path_mode`: `workspace`（工作区内放权）/ `readonly`（全局只读）/ `read_ext`（白名单只读）/ `full`（完全放开）
- `extra_allowed_paths[].mode`: `read` / `write`
- `.runtime` 始终拦截；`config/` 在 workspace 外，模型够不到
- 模型不可写；mtime 热刷新

### 多 Agent Profile + 能力模式 + 专家模式 `config/profiles.json`
```json
{
  "default": "coder-normal",
  "profiles": {
    "chat-strict": {
      "description": "仅聊天（tools=false）",
      "model": null,
      "capabilities": {"tools": false, "skills": false, "memory": true},
      "allowed_tools": ["fs_read", "fs_list", "get_current_date", "finish_task"],
      "blocked_tools": ["run_shell", "python_execute", "fs_write", "fs_append", "call_api"],
      "path_mode": "workspace",
      "system_prompt_extra": "当前处于 strict 模式：只能读取信息，不能修改文件或执行命令。",
      "history_token_budget": 4000
    },
    "coder-normal": {
      "description": "默认：全工具 + 技能 + 记忆",
      "model": null,
      "capabilities": {"tools": true, "skills": true, "memory": true},
      "allowed_tools": null, "blocked_tools": [],
      "path_mode": null, "system_prompt_extra": "", "history_token_budget": null
    },
    "coding":    {"description": "专家模式·编码",   "capabilities": {"tools": true, "skills": true, "memory": true}, "path_mode": "workspace", ...},
    "modeling":  {"description": "专家模式·建模",   "capabilities": {"tools": true, "skills": true, "memory": true}, "blocked_tools": ["run_shell", "python_execute", "call_api"], ...},
    "multimodal":{"description": "专家模式·多模态", "capabilities": {"tools": true, "skills": true, "memory": true}, ...}
  }
}
```
- **`capabilities`（模式开关）**：`{tools, skills, memory}` 组合 → 仅聊天（`tools=false`）/ 带工具 / 带技能 / 带工具和技能 / 仅聊天+知识库（`tools=false, skills=false, memory=true`）
- `allowed_tools`: `null` 不限制；非空白名单；`blocked_tools` 黑名单优先
- `path_mode`: `null` 用全局；非空覆盖
- `history_token_budget`: `null` 用模型窗口；非空覆盖压缩 soft（hard = 1.5×）
- 切换：`get("system.profile").switch("chat-strict")`（全局生效，立即生效）

### 运行后端 API 模式
```bash
python entrypoints/api_server.py
# http://127.0.0.1:8080/docs
```
接口：
- `GET /health`（profile + tools_count）
- `GET /models`（模型列表 + 当前；`LLMProvider.list_detail()`）
- `GET /config`（当前解析后的配置 + 来源追踪 env/profile/default）
- `GET /profiles` / `POST /profiles/switch`
- `GET /tools`（当前 profile 过滤后的工具）
- `GET /sessions` / `POST /sessions` / `DELETE /sessions/{id}` / `PATCH /sessions/{id}`
- `GET /sessions/{id}/messages` / `GET /sessions/{id}/traces`
- `GET /approvals`（待审批列表）
- `POST /approvals/{id}`（`{decision: allow|deny, scope: once|always|never_ask}`）
- `POST /chat`（非流式，支持 `resume`）/ `POST /chat/stream`（SSE，支持 `resume`）

**SSE 事件协议**（`data` 均为 JSON 字符串）：
| event | data |
|---|---|
| `tool_call` | `{"name","args","time","desc"}` |
| `tool_result` | `{"preview","time","desc"}` |
| `text_done` | `{"time","desc"}` |
| `reasoning` | `{"time","content"}` |
| `approval_required` | `{"type":"approval","items":[{"approval_id","tool","args","reason"}]}` |
| `meta` | `{"status","traces"}`（status: done / interrupted / error） |
| `message` | `{"text"}` |
| `end` | `{"status":"done"|"interrupted"}` |
| `error` | `{"error"}` |

> 无鉴权（本地/内网）；暴露公网前需加 token。

### 人工审批（HITL）流程
1. `POST /chat/stream {session_id, query}` → 模型调需审批工具 → 图 `interrupt` 挂起 → SSE `approval_required` + `meta {status: interrupted}` + `end {status: interrupted}`
2. 前端弹 6 按钮 → `POST /approvals/{id} {decision, scope}`（`allow`/`deny` + `once`/`always`/`never_ask`）→ `ApprovalManager.decide`
3. `POST /chat/stream {session_id, resume: {"approval_id": id}}` → `Command(resume)` 恢复 → 放行/拒绝 → 模型继续 → SSE `end {status: done}`
- `always` / `never_ask` 写 `workspace/.runtime/approvals.json` + `approvals` 表（下次同 sig 不弹）
- `once` 一次性（`after_tool` 钩子消费，下次同 sig 再弹）

### 扩展能力（模型自改，热生效）
- **扩命令/域名/方法白名单**：编辑 `workspace/memory/sandbox_policy.json`
  ```json
  {"extra_allowed_commands": ["ffmpeg"], "extra_allowed_domains": ["api.example.com"], "extra_allowed_methods": ["POST"]}
  ```
- **装外部 MCP 插件**：编辑 `workspace/memory/mcp_registry.json`
- **扩展技能**：在 `workspace/memory/agent/skills/<name>/SKILL.md` 写 frontmatter + SOP

---

## 🧪 测试与质量

- **47 个 pytest 测试**（`tests/`）：
  - 内核独立性（静态扫描 core 不 import extensions + 裸跑 + sys.modules 零 extensions）
  - 配置解析优先级（env > profile > 默认、profile 切换即时生效、无 system.config 兜底读 env）+ 来源追踪（env/profile/default 三态）
  - 沙箱安全（marker 绕过、变量路径 open 被拦、9 个 SSRF 内网 URL、env 白名单、start 穿越）
  - 契约语义（`repeat_signature`/`is_terminal_tool`/`extract_reasoning`/`extract_finish_summary`、graph 源码零工具名、Protocol 语义）
  - memory 语义（session_history 只留最终回答、execution_trace 保留 tool_calls）
  - 事件协议（SSE 格式化 + 事件常量）
  - 上下文压缩（未超阈值不压 / 长输出压缩 / 保护区 / 高优先级保留）
  - 工具语义（repeat_signature 规则 / is_terminal_tool / extract_finish_summary / 默认回退）
- **ruff**：`pyproject.toml` 配置（E/F/W/I/UP/B 规则组），`ruff check .` 零告警。
- **mypy**：`mypy core` 零错误（内核起步，逐步扩 extensions）。
- **CI**：`.github/workflows/ci.yml`（push/PR 跑 ruff + mypy + pytest）。

---

## 🗺️ 下一步演进规划 (Roadmap to V5.0)
1. **Web 前端**：基于现有 FastAPI 接口（会话/Profile/工具/对话 SSE/审批/配置）做 Vue/React 前端。
2. **梦境调度器**：独立进程 + 定时反思 `daily_logs` 折叠记忆。
3. **结构化记忆检索**：记忆库文件数 > 100 时引入标签索引。
4. **多 Agent 协作 / 桌面打包**：消息总线 + 子 Agent；PyInstaller/Nuitka（`paths.py` 已预留 `sys.frozen`）。

> ✅ 已完成：`AsyncSqliteSaver`/`SqliteSaver` 图状态持久化（`checkpoints.db`）、WAL 并发、模型热刷新、配置来源追踪、LLM 重试按异常类型、MCP 异步化 + 超时延迟重启、logger env 级别/文件输出、权限三档 + 模式 5 种 + 专家模式、HITL 审批（6 选项 + 记忆 + interrupt 挂起-恢复 + 前端/CLI + hook 收口）。

---

## 🤝 贡献与反馈
欢迎提交 Issue 或 Pull Request。如果你觉得这个项目有意思，请点一个 ⭐ Star！