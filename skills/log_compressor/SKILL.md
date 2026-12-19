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
1. 调 `get_current_date` 拿今天日期（格式 YYYY-MM-DD）。
2. 调 `fs_list` 列 `memory/daily_logs/`，找出文件名 `YYYY-MM-DD.md` 中日期**早于今天 7 天**的日志。
   - 已含 `已归档至` 标记的跳过（幂等）。
   - 若没有符合条件的日志，直接 `finish_task` 汇报“无需要合并的日志”。
3. 逐个 `fs_read` 读取这些旧日志，提炼 **3-5 条关键事件**（只保留：学到了什么 / 踩了什么坑 / 用户偏好变化）。
4. 调 `fs_write` 写入 `memory/agent/lessons/merged_YYYY-MM-DD.md`（YYYY-MM-DD 为今天），**必须带 frontmatter**：

```markdown
---
name: merged_YYYY-MM-DD
description: 合并 N 天日志的关键经验
tags: [auto_merged, weekly]
created: YYYY-MM-DD
last_accessed: YYYY-MM-DD
importance: medium
maturity: draft
summary: 合并 N 天日志，提炼 M 条关键经验
---

# 合并日志 YYYY-MM-DD

（来源：daily_logs/YYYY-MM-DD.md 等 N 个文件）

- [来源日期] 事件 → 教训
- ...
```

5. 调 fs_read 读 memory/agent/lessons/index.md，然后调 fs_write 更新它（追加一行指向新文件，保留已有条目）：

```text
- [merged_YYYY-MM-DD.md](merged_YYYY-MM-DD.md) — 合并 N 天日志的关键经验
```

6. 归档原日志（覆盖，不删除）：对每个已合并的 memory/daily_logs/YYYY-MM-DD.md，调 fs_write 把内容覆盖为：

```markdown
> 📦 已归档至 `memory/agent/lessons/merged_YYYY-MM-DD.md`
⚠️ 不要用 run_shell 的 del / rm 删除原日志——沙箱白名单不含 rm/del，会被拦截。归档指针保留可追溯性且不触发沙箱。先确认第 4 步的 merged 文件已写入成功，再做这一步。
```

7. 调 finish_task 汇报：合并了多少个日志文件、提炼了多少条关键经验、写入的 merged 文件名。

# 核心原则
宁可少提炼，不可丢关键教训（用户偏好、失败原因、工具坑）。

合并后的文件必须带 frontmatter（tags + summary + created/last_accessed/importance/maturity），供未来检索。

原日志用归档指针覆盖，不物理删除（可追溯 + 不触发沙箱）。

幂等：已含“已归档至”的日志跳过，重复执行不产生重复 merged 条目。

若 memory/agent/lessons/merged_YYYY-MM-DD.md 已存在（同日多次整理），先 fs_read 读它，追加新内容而不是覆盖。