import os
import sys
import concurrent.futures
from ddgs import DDGS


TIME_LIMIT=10
def search_web(query: str, max_results: int = 3) -> str:
    """
    当需要查询实时新闻、最新资讯，或者你的内部知识库无法回答时，使用此工具进行联网搜索。

    :param query: 搜索关键词，例如 '2024年诺贝尔物理学奖'
    :param max_results: 返回的最大结果数量，默认为 3 条
    """
    print(f"  -> [联网搜索] 正在搜索: {query}", file=sys.stderr)

    # 定义一个内部函数，把实际耗时的工作包起来
    def _do_search():
        # 注意：这里加上了 timeout=8，限制底层 requests 的连接和读取时间
        return DDGS().text(query, max_results=max_results, backend="bing", timeout=8)

    try:
        # 创建一个线程池，最多只有 1 个线程干活
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            # 提交任务
            future = executor.submit(_do_search)

            # 核心：等待任务完成，最多等 10 秒
            results = future.result(timeout=TIME_LIMIT)

        if not results:
            return "未搜索到相关结果。"

        output = []
        for i, res in enumerate(results, 1):
            output.append(f"【结果 {i}】\n标题: {res.get('title')}\n摘要: {res.get('content')}\n链接: {res.get('url')}")

        return "\n\n".join(output)

    except concurrent.futures.TimeoutError:
        return f"❌ 联网搜索超时（超过 {TIME_LIMIT} 秒无响应），请检查网络或稍后重试。"
    except Exception as e:
        return f"❌ 联网搜索失败: {e}"


import requests
from bs4 import BeautifulSoup


def scrape_webpage(url: str) -> str:
    """
    读取指定网页的完整正文内容，并提取纯文本。
    当你不满足于搜索摘要，需要深度阅读网页时使用。

    :param url: 完整的目标网址，如 'https://example.com'
    """
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        res = requests.get(url, headers=headers, timeout=10)
        res.raise_for_status()

        soup = BeautifulSoup(res.text, 'html.parser')

        # 剔除脚本和样式
        for script in soup(["script", "style"]):
            script.decompose()

        text = soup.get_text()
        # 清理多余换行
        lines = (line.strip() for line in text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        clean_text = '\n'.join(chunk for chunk in chunks if chunk)

        # 防止爆上下文，截断
        return clean_text[:3000] + "\n... (内容过长已截断)" if len(clean_text) > 3000 else clean_text
    except Exception as e:
        return f"读取网页失败: {e}"