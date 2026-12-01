这份总结文档已经为你整理完毕。它采用了**“架构师视角”**，将你这段时间从零开始搭建的 **AgentOS-Next** 进行了全方位的归档。

你可以直接复制下面的内容，保存为 `README.md` 或 `Project_Status.md`。在未来的新会话中，你只需要把这份文档发给我，我就能瞬间恢复记忆，无缝衔接接下来的开发。

---

# 🤖 AgentOS-Next 项目全景状态报告

## 📌 1. 项目概述
**AgentOS-Next** 是一个基于 **LangGraph + MCP (Model Context Protocol) + 本地大模型 (Ollama)** 构建的高级个人 AI Agent 操作系统。
它的核心理念是将“前台对话大脑”与“后台异步记忆/工具执行”彻底解耦，通过状态机（StateGraph）实现自主规划、工具调用、自我反思和长期记忆的闭环。

---

## 🏗️ 2. 核心目录架构
目前项目的整体目录结构如下：

```text
AgentOS-Next/
├── core/                        # 核心底座
│   ├── context_manager.py       # 大管家：负责上下文组装、滑动窗口、注入技能与记忆
│   ├── consolidation_worker.py  # 后台工人：定时从热记忆提炼事实，存入冷/暖记忆
│   ├── mcp_client.py            # 双引擎通信底座（自定义本地同步引擎 + 官方外部异步引擎）
│   ├── mcp_host.py              # 工具调度中心：拉取、筛选、合并本地与官方工具
│   ├── mcp_server.py            # 本地工具服务端（动态扫描热/冷工具）
│   ├── memory_manager.py        # 向量库底层（封装了 Chroma，但目前可能处于过渡状态）
│   └── skill_router.py          # 技能路由：扫描 YAML 元数据，实现渐进式披露
├── mcp_servers/                 # 工具仓库（按冷热分类）
│   ├── hot/                     # 热工具（高频，默认加载）
│   │   ├── file_server.py       # 读写、检索文件
│   │   ├── memory_server.py     # 记忆管理（长短记忆、RAG检索）
│   │   ├── system_server.py     # 系统交互（ask_user, finish_task, 时间）
│   │   └── web_server.py        # 联网搜索与网页解析
│   └── cold/                    # 冷工具（低频，动态加载）
│       ├── exec_server.py       # 沙箱代码执行
│       └── system_server.py     # 沙箱 CMD 执行（run_windows_cmd）
├── skills/                      # 技能库（按渐进式披露规范组织）
│   ├── email_writer/            # 包含 SKILL.md (SOP)、子文档、专属脚本
│   ├── bigdata_troubleshooter/  # 大数据集群排障技能
│   └── ...
├── memorys/                     # 记忆存储
│   ├── hot_memory.json          # 短期热记忆（最近N条对话）
│   ├── episodic_log.md          # 暖记忆（时间线事件）
│   ├── pending_consolidation.json # 待处理队列
│   └── my_memory_db/            # 冷记忆（Chroma 向量库，存事实）
├── graph.py                     # 主图拓扑（LangGraph 核心引擎）
├── app.py                       # Streamlit 前端 UI
└── config.py                    # 全局配置（路径、黑白名单、API Key）
```

---

## ⚙️ 3. 核心机制与实现状态

### 🧠 3.1 上下文与任务规划（Context & Planning）
*   **大管家（ContextManager）**：负责将所有信息打包成 `final_msgs`。它采用了**滑动窗口**限制上下文长度，并且维护了 `task_plan`（任务规划列表）和 `current_step`（当前步骤）。
*   **技能注入（渐进式披露）**：只将技能的 `name` 和 `description`（YAML 头部）注入系统提示词（第一层），当模型决定使用技能时，调用 `read_skill_sop` 加载核心流程（第二层），需要细节时调用 `read_skill_detail`（第三层）。
*   **计划即工具（Plan-as-a-Tool）**：抛弃了硬编码拆解，让主模型主动调用 `create_task_plan` 工具上报计划。图引擎拦截此工具，将步骤写入 `task_plan`。

### 🛠️ 3.2 工具调度与双引擎（MCP Host）
*   **本地引擎**：基于 `subprocess` 和标准输入输出（stdio），手搓的 MCP 协议。支持**冷热工具分离**（`activated` 状态控制）。
*   **官方引擎**：通过 `langchain-mcp-adapters` 接入业界标准 Node.js 工具（如官方文件系统），并在 `mcp_host.py` 中使用 **Tool RAG (余弦相似度)** 进行智能语义筛选，防止上下文爆炸。
*   **官方工具优先屏蔽**：为避免冲突，官方文件读写工具已屏蔽，强制使用本地原生沙箱工具。

### 💾 3.3 三级记忆系统（Memory Architecture）
*   **热记忆（短期）**：存在 `hot_memory.json` 中，严格保持最近 N 条对话，前台通过滑动窗口截断。
*   **冷记忆（事实）**：存在 Chroma 向量库中，通过 `recall_user_memory` 语义检索。
*   **暖记忆（事件）**：存在 `episodic_log.md` 中，带时间戳与类型（FACT/EVENT/PREFERENCE），通过 `read_recent_events` 按时间线读取。
*   **异步巩固（ConsolidationWorker）**：后台每 2 分钟扫描热记忆，用 3B 小模型提炼出干货事实，自动去重后存入冷/暖记忆。

### 🕸️ 3.4 LangGraph 主图拓扑
目前的主图节点包括：
1.  `manager`（大管家）：查记忆、拼装 System Prompt、筛选工具。
2.  `agent`（主代理）：执行 9B 模型推理，决定调工具还是直接回答。
3.  `update_plan`（计划更新）：拦截 `create_task_plan` 调用，更新黑板。
4.  `should_continue`（路由）：判断模型意图（去工具、结束、推进下一步、或更新计划）。
5.  `tools`（执行器）：同步/异步兼容执行 MCP 工具，失败后注入 SystemMessage 熔断重试。
6.  `progress`（进度推进）：当前步骤完成，`current_step + 1`，回到大管家。

---

## 🎯 4. 当前能力与已实现场景

1.  **代码自我编写与执行**：成功让 Agent 自主写出 200 多行的 Pygame 游戏和 Canvas 网页游戏，保存到 `workspace/`，并调用系统默认浏览器成功弹出窗口游玩。
2.  **安全沙箱**：手写了 `run_windows_cmd`，包含正则黑白名单校验、`cwd` 目录限制、超时阻断、异步非阻塞处理（`Popen` 防阻塞）。
3.  **多工具并行感知**：模型能够一次响应发起多个工具调用（如同时查文件和搜索）。
4.  **后台去重**：3B 工人在提炼记忆时，成功实现了基于向量相似度（距离 < 0.4）的语义去重，避免了记忆库膨胀。
5.  **长任务闭环**：针对多步任务，能够上报计划，依靠 `progress` 节点强制推演后续步骤。

---

## 🚧 5. 当前面临的问题与未完成项（遗留 Bug）
1.  **`ask_user` 工具卡死**：目前的 `ask_user` 实现（`input()` 或 `sleep` 轮询）会阻塞 Streamlit 主线程。计划将其改造为“基于 LangGraph 中断（interrupt）”的机制，将问题直接返回给前端，等待用户再次输入。
2.  **管道污染**：后台执行 `python xxx.py` 时，子进程的 `print` 偶尔会污染 MCP 的 stdio 通信，导致 `[警告] 拦截到非 JSON 输出`。虽然修改了 `Popen` 的 `DEVNULL`，但仍需注意进程残留。
3.  **9B 模型的“语境遗忘”**：在处理极长上下文（如读取大文件后要求优化）时，9B 模型容易忽略系统提示，直接输出大段废话而不调用写文件工具，或者发生幻觉（如声称自己无法打开浏览器）。
4.  **双引擎冲突**：本地手搓的 `write_file` 与官方的 `write_file` 名字冲突问题，目前通过 `BLOCKED_STANDARD_TOOLS` 屏蔽官方工具解决，但后续需要更优雅的命名空间。
5.  **外部搜索受限**：`ddgs` 容易被墙或超时，偶尔拉不到真实新闻。

---

## 💻 6. 开发/环境运行须知
*   **运行环境**：Windows 10/11, Python 3.12
*   **虚拟环境**：`.venv`
*   **模型**：使用 Ollama 运行 `qwen3.5:9b`（主推理）和 `qwen2.5:3b`（后台提炼/任务拆分）。
*   **启动命令**：`streamlit run app.py`
*   **安装依赖**：`pip install streamlit langgraph langchain-ollama langchain-mcp-adapters ddgs beautifulsoup4 requests`

---
*注：在后续的对话中，如果我（AI）出现“失忆”，请随时发送此文档唤醒我的上下文。我们可以继续从“遗留 Bug”处接着修。*