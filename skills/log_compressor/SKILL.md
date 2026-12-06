---
name: log_compressor
description: 当需要压缩历史日志、合并过期 daily_logs、或用户要求"整理记忆"时使用此技能。
---

# 🗜️ 记忆折叠技能 (Log Compressor)

## 触发条件
- `memory/daily_logs/` 下文件超过 14 个
- 用户说"整理一下记忆" / "压缩日志"
- 每周日例行维护

## 执行流程
1. 调 `get_current_date` 拿今天日期。
2. 调 `fs_list` 列 `memory/daily_logs/`，找出 **7 天前**的日志文件。
3. 逐个 `fs_read` 读取，提炼 **3-5 条关键事件**（只保留"学到了什么/踩了什么坑/用户偏好变化"）。
4. 调 `fs_write` 写入 `memory/agent/lessons/merged_YYYY-MM-DD.md`，格式：

tags: [auto_merged, weekly]
summary: 本周关键经验 X 条
[日期] 事件 → 教训

5. 调 `fs_write` 更新 `memory/agent/lessons/index.md`，追加一行指向新文件。
6. **删除**已合并的原始日志：调 `run_shell` 执行 `del`（Windows）或 `rm`（Linux）—— **此步需人工审批**。
7. 调 `finish_task` 汇报合并了多少文件、提炼了多少条。

## 核心原则
- 宁可少提炼，不可丢关键教训（用户偏好、失败原因、工具坑）。
- 合并后的文件必须带 frontmatter（tags + summary），供未来 `memory_search` 检索。
- 删除原日志前必须确认新文件已写入成功。