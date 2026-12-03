# 🗂️ 记忆库总览

```
memory/
├── README.md              # 本文件：记忆架构说明与维护规则
├── user/
│   ├── profile.md         # 用户画像（身份、背景、目标）
│   └── preferences.md     # 用户偏好（风格、格式、禁忌）
├── agent/
│   ├── skills/            # 技能库（渐进式披露）
│   │   ├── index.md       # 技能索引（新增技能必须登记）
│   │   ├── email_writer/SKILL.md
│   │   └── skill_creator/SKILL.md
│   ├── lessons/           # 踩坑经验
│   │   └── index.md       # 经验索引
│   └── memories/          # 其它长期事实性记忆
│       └── README.md
├── resources/             # 外部资料
│   └── index.md           # 资源索引（增删文件必须同步）
└── daily_logs/            # 每日事件日志 YYYY-MM-DD.md
```

## 维护规则
1. **先查索引再读文件**：`resources/index.md`、`skills/index.md`、`lessons/index.md`。
2. **精准沉淀**：用户信息 → `user/`；流程能力 → `agent/skills/`；踩坑 → `agent/lessons/`；外部资料 → `resources/`；事件 → `daily_logs/`。严禁混写。
3. **日志命名**：写日志前先调用 `get_current_date`，文件名为 `YYYY-MM-DD.md`。
4. **索引同步**：`resources/`、`skills/`、`lessons/` 有任何增删，必须更新对应 `index.md`。
5. **不重复读**：上下文中已有的文件内容不再重复 `fs_read`。
