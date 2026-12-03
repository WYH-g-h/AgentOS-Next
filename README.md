***

# 🤖 AgentOS-Next 项目全景状态报告 (V2.0 究极进化版)

## 1. 项目概述
AgentOS-Next 是一个基于 LangGraph + MCP (Model Context Protocol) + 双引擎模型 (DeepSeek 云端/本地 Ollama) 构建的高级个人 AI Agent 操作系统。

项目彻底抛弃了臃肿的“向量库+后台小模型提炼”架构，全面倒向 **“极简原语 + 文件即记忆 (File as State)”** 的哲学。通过全异步状态机和人类在环（Human-in-the-loop）审批，实现了极高透明度的自主规划、代码编写与自我进化能力。

## 2. 核心目录架构

```text
AgentOS-Next/
├── core/
│   ├── mcp/                     # MCP 通信目录
│   │   ├── mcp_client.py        # 极简通信底座（同步管道，轻量级）
│   │   ├── mcp_host.py          # 工具调度中心：拉取本地工具 + 动态加载外部插件
│   │   └── mcp_server.py        # 本地工具服务端（自动扫描 mcp_servers/，含 kwargs 解包）
│   ├── context_manager.py       # 大管家：上下文切片、防重复读取、纯文本清洗
│   ├── memory_manager.py        # 记忆底座：初始化文件树、存读 chat_history 与 trace
│   └── skill_router.py          # 技能路由：扫描 memory/agent/skills/ 下的 YAML
├── mcp_servers/                 # 工具仓库（9 个原生基础原语）
│   └── native_tools.py          # fs_read, fs_write, fs_list, run_shell, get_current_date 等
├── workspace/                   # 🌟 Agent 的唯一数据源与工作区
│   ├── mcp_registry.json        # 动态 MCP 插件注册表（供 mcp_install_plugin 写入）
│   └── memory/                  # 🧠 B+ 树记忆库
│       ├── chat_history.json    # 短期热记忆（最近20条纯净对话）
│       ├── execution_trace.json # 全量轨迹（给开发者 Debug 用）
│       ├── README.md            # 记忆库总索引地图
│       ├── user/                # 用户画像与偏好 (profile.md, preferences.md)
│       ├── agent/               
│       │   ├── skills/          # 渐进式披露技能库（含 index.md 和 AI 自创技能）
│       │   ├── lessons/         # 踩坑经验库（含 index.md）
│       │   └── memories/        # 长期事实性记忆
│       ├── resources/           # 外部资料库
│       └── daily_logs/          # 每日事件日志 (YYYY-MM-DD.md)
├── graph.py                     # LangGraph 主图拓扑（全异步 async def）
├── app.py                       # Streamlit 前端 UI（支持异步流和审批拦截）
└── config.py                    # 全局路径、黑白名单、模型环境配置
```

## 3. 核心机制与实现状态 (全异步重构)

### 3.1 上下文清洗与技能调度
*   **上下文纯净器**：`context_manager.py` 在 `pack_context` 时，强制剔除了所有带 `tool_calls` 的 `AIMessage` 和 `ToolMessage`。这是彻底根除云端 API `400 报错`（工具结果不对齐）的终极必杀技。
*   **技能渐进式披露**：`skill_router.py` 只扫描 `memory/agent/skills/` 下的目录，并将元数据注入 System Prompt。Agent 需要技能时，自己用 `fs_read` 去读说明书。
*   **防重复读取**：Prompt 中死命令规定，如果上下文已有文件内容，禁止重复调用 `fs_read`。

### 3.2 MCP 与动态插件系统
*   **极简本地引擎**：通过 `sys.stdin` 和 `sys.stdout` 通信。`discover_tools` 会自动扫描 `native_tools.py` 里的所有函数。在 `main()` 里完美处理了官方 SDK 传来的 `kwargs` 套娃参数。
*   **动态外部插件**：主代理可通过调用 `mcp_install_plugin` 工具，自主把 Playwright 等外部插件写入 `workspace/mcp_registry.json`。

### 3.3 突破性的“文件系统即记忆” (VFS)
*   **抛弃了 Chroma 和 Embedding**：极简、透明、零显存占用。
*   **分层记忆**：基于大模型极其聪明的 `fs_write` 操作，自主将不同维度的信息写入 `user/`、`agent/`、`resources/`、`daily_logs/` 等不同分区。
*   **自主索引维护**：Agent 会在写文件后，极其自觉地更新各个目录下的 `index.md` 和 `README.md`。

### 3.4 安全沙箱与人类在环 (Human-in-the-loop)
*   **安全围栏**：`run_shell` 在 `workspace/` 沙箱内运行，包含正则黑名单校验、超时阻断。
*   **完美的人类审批（图打断）**：`graph.py` 中配置了 `interrupt_before=["approval"]`，并在 `should_continue` 中拦截了 `run_shell` 和 `mcp_install_plugin`。
*   **前端审批流**：`app.py` 完美利用 `engine.astream(None)` 实现异步恢复，并通过检测 `current_state.next` 渲染“同意 / 拒绝”按钮，配合 `asyncio.run()` 完美解决 Streamlit 的线程冲突。

## 4. 当前能力与高光时刻
1.  **“换芯”成功 (DeepSeek)**：从 9B 切换至 DeepSeek，Agent 的智商发生了质的飞跃，能够执行极其复杂的多步编排。
2.  **震惊四座的浏览器自动化**：让 Agent 自主写 Python 脚本（Playwright），自主发现后台运行超时问题，自主用 `time.sleep(8)` 强等待校验，最终成功截出百度首页的 `baidu.png`。
3.  **自我沉淀知识**：在解决 Playwright 截图中踩坑后，Agent 极其优雅地将经验和模板写入了 `memory/agent/lessons/playwright-screenshot.md`。
4.  **深度规划记忆库**：自动帮你规划并建立了完美的 `memory/` 目录骨架、索引地图和日志规范。

## 5. 当前面临的挑战与下一步 (遗留规划)
1.  **外部网络限制**：`npx` 拉取外部 MCP 插件（如 Playwright MCP、Puppeteer）极容易被墙，目前已被官方 Python `playwright` 库替代。后续可以考虑通过挂载代理解决。
2.  **文件系统的膨胀整理**：随着 `lessons` 和 `daily_logs` 文件增多，日后需要写一个“定期整理技能”或者利用大模型去合并冲突、下线旧文件。
3.  **多模态缺失**：目前的交互纯靠文本，后续可以考虑接入 `llava` 等多模态模型，让 Agent 能“看懂”它自己截的图。
4.  **UI 美化**：Streamlit 的聊天流式渲染有时会稍微卡顿，未来可以做前后端分离（FastAPI + Vue/React）。

## 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11, Python 3.12, 必须安装 Node.js (支持 npx)
*   **核心依赖**：`pip install streamlit langgraph langchain-ollama langchain-openai nest-asyncio python-dotenv`
*   **环境变量**：需配置 `DEEPSEEK_API_KEY`，或切换至本地 `OLLAMA`。
*   **启动命令**：`streamlit run app.py`

---