# 🧠 记忆库总索引 (Memory Master Index)

## 1. 用户画像与偏好 (user/)
- 包含：`user/profile.md` (基本信息), `user/preferences.md` (沟通偏好)。

## 2. Agent 自身经验 (agent/)
- 包含：`agent/skills/` (技能库), `agent/lessons/` (经验教训), `agent/memories/` (长期事实与长任务进度)。

## 3. 外部知识与资源 (resources/)
- 当前资源子索引：请查阅 `resources/index.md`。

## 4. 每日日志 (daily_logs/)
- 按 YYYY-MM-DD.md 格式存放。

（提示：为保持上下文精简，此处仅为顶层导航。若需查找具体文件，请先查看子目录下的 index.md）


## 5. 系统策略文件（可直接编辑，改完下次生效）
- `memory/sandbox_policy.json`：沙箱白名单扩展。结构：
  `{"extra_allowed_commands": ["ffmpeg"], "extra_allowed_domains": ["api.example.com"]}`
  （仅做追加，不能移除默认白名单和黑名单）
- `memory/mcp_registry.json`：外部 MCP 插件注册表，编辑后下轮自动生效。
