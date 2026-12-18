---
name: github
description: 查询 GitHub 仓库、代码、Issue、Release 的 SOP（使用 call_api 调 api.github.com）
---

# GitHub 数据获取技能

## 认证
`call_api` 调 `api.github.com` 时若环境有 `GITHUB_TOKEN`，`before_tool` 钩子会自动注入 `Authorization: Bearer <token>`，**不要手写 token 到 headers**。

## 常用端点（全部 GET）
| 目的 | 端点 |
|---|---|
| 仓库信息 | `/repos/{owner}/{repo}` |
| 搜索仓库 | `/search/repositories?q=<query>&sort=stars&per_page=10` |
| 搜索代码（需 token） | `/search/code?q=<query>` |
| 文件内容 | `/repos/{owner}/{repo}/contents/{path}` |
| 目录列表 | `/repos/{owner}/{repo}/contents/{dir}` |
| 最新 Release | `/repos/{owner}/{repo}/releases/latest` |
| Issues | `/repos/{owner}/{repo}/issues?state=open&per_page=10` |
| 最近提交 | `/repos/{owner}/{repo}/commits?per_page=10` |

## 文件内容解码
`contents` 端点返回 `{"content": "<base64>", "encoding": "base64"}`。用 `python_execute`：
```python
import base64, json
data = json.loads(open("outputs/file.json").read())
print(base64.b64decode(data["content"]).decode("utf-8"))