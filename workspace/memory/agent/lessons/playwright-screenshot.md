# Playwright 截图经验（Windows / 本机环境）

## 环境事实
- Python 解释器：`D:\python学习\Agent\.venv`（venv 已装 playwright，chromium 浏览器可用）
- 工作区：`D:\python学习\Agent\AgentOS-Next\workspace`

## 可用模板
```python
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto("https://www.baidu.com", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2000)
    page.screenshot(path="baidu.png", full_page=False)
    browser.close()
```

## 踩坑
1. `run_shell` 执行 `python xxx.py` 会被**后台启动**，命令立即返回，此时产物文件可能还没生成。
   → 不要马上 `dir` 检查，用 `python -c "import time,os; time.sleep(8); ..."` 等待后再校验。
2. `timeout /t` 命令被沙箱白名单拦截，不能用它做等待。
3. 校验图片可用 PIL：`Image.open(...).size`。
4. 国内访问百度建议 `wait_until="domcontentloaded"` + 额外 `wait_for_timeout`，避免 networkidle 超时。
