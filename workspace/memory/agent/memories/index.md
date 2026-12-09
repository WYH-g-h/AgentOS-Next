# 🧠 长期事实索引

记录稳定的客观事实：环境信息、路径、版本、配置值、已确认的结论。

## 事实清单

| 编号 | 主题 | 内容摘要 | 文件 |
|---|---|---|---|
| M-20261209-01 | 工作区环境 | 工作区根路径 `D:\pythonѧϰ\Agent\AgentOS-Next\workspace`，含 `memory/` 与 `outputs/` 两区 | 本文件 |
| M-20261209-02 | 记忆库目录结构 | memory 下分 user / agent / resources / daily_logs / sessions / traces | 本文件 |

## 事实详情

### M-20261209-01 工作区环境
- 工作区根路径：`D:\pythonѧϰ\Agent\AgentOS-Next\workspace`（路径中含非 ASCII 目录名，shell 输出可能显示为乱码，属正常现象）。
- 顶层结构：`memory/`（记忆库）、`outputs/`（产出区，所有生成文件必须落在此处）。
- 来源：2026-12-09 实测 `dir /s /b`。
- 有效期：长期，路径变更时复核。

### M-20261209-02 记忆库目录结构
- `memory/index.md`：总索引
- `memory/mcp_registry.json`：MCP 插件登记表
- `memory/user/`：profile.md、preferences.md、index.md
- `memory/agent/`：skills/、lessons/、memories/
- `memory/resources/`：外部资料
- `memory/daily_logs/`：按 YYYY-MM-DD.md 存放
- `memory/sessions/`、`memory/traces/`：会话与执行轨迹
- 来源：2026-12-09 实测。
- 有效期：长期。

## 记录模板

```markdown
# M-YYYYMMDD-序号 主题

## 事实
客观描述。

## 来源
如何得知（用户告知 / 实测 / 文档）。

## 有效期
长期 / 需定期复核
```

## 最后更新
- 2026-12-05：建立索引骨架
- 2026-12-09：新增 M-20261209-01（工作区环境）、M-20261209-02（记忆库目录结构）

> 最后更新: 2026-12-09
