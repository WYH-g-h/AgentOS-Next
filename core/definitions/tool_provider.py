# core/definitions/tool_provider.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class ToolProviderProtocol(Protocol):
    async def get_tools(self) -> list: ...

    def get_tools_cached(self) -> list: ...

    # ---- 以下为可选语义方法：内核通过 getattr 探测，缺失时用默认回退 ----

    def repeat_signature(self, tool_name: str, args: dict) -> str:
        """工具调用的结构指纹（重复调用检测）。默认回退：全参数 md5。"""
        ...

    def is_terminal_tool(self, tool_name: str) -> bool:
        """该工具是否为任务终止工具（如 finish_task）。默认回退：False。"""
        ...

    def extract_finish_summary(self, tool_call: dict) -> str:
        """
        从终止工具的 tool_call 里提取 summary（用于 UI 展示 finish_task 的总结）。
        默认回退：返回空字符串。扩展可覆写（如 finish_task 取 args["summary"]）。
        """
        ...
