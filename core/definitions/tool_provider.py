# core/definitions/tool_provider.py
from typing import Protocol, runtime_checkable


@runtime_checkable
class ToolProviderProtocol(Protocol):
    async def get_tools(self) -> list: ...

    def get_tools_cached(self) -> list: ...

    # ---- 以下为可选语义方法：内核通过 getattr 探测，缺失时用默认回退 ----

    def repeat_signature(self, tool_name: str, args: dict) -> str:
        """
        返回工具调用的「结构指纹」，用于重复调用检测。
        默认实现（内核回退）：f"{tool_name}::{md5(json(args))}"。
        扩展可覆写以按工具语义定制（如 call_api 按 method+host+path、
        fs_* 按路径、run_shell 按首段命令、python_execute 按代码前缀）。
        """
        ...

    def is_terminal_tool(self, tool_name: str) -> bool:
        """
        该工具是否为「任务终止工具」（如 finish_task）。
        默认实现（内核回退）：False。
        扩展可覆写，返回 True 的工具会在工具节点标记 finished，触发图结束。
        """
        ...
