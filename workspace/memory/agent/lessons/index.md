# ⚠️ 踩坑经验索引

记录失败教训与避雷清单，避免重复犯错。

## 经验清单

| 编号 | 主题 | 一句话教训 | 文件 |
|---|---|---|---|
| L-20261218-01 | 沙箱内跑 Python / 浏览器自动化 | 只能用 python_execute + runpy.run_path 跑脚本；playwright 已装好可直接用 | `browser_automation_sandbox.md` |

## 记录模板

```markdown
# L-YYYYMMDD-序号 主题

## 现象
发生了什么。

## 根因
为什么会这样。

## 正确做法
下次应该怎么做。

## 关联
相关技能 / 文件
```

## 最后更新
- 2026-12-05：建立索引骨架
- 2026-12-18：新增 L-20261218-01 沙箱内 Python 执行与浏览器自动化

> 最后更新: 2026-12-18

| L-20261222-01 | Blender MCP 建模 | 节点按 bl_idname 取、灯光属性先 hasattr、渲染图要 copy 回 outputs | `blender_mcp_pitfalls.md` |
