from typing import Protocol, runtime_checkable


@runtime_checkable
class SandboxProtocol(Protocol):
    def confine(self, tool_name: str, args: dict) -> str | None:
        """
        返回 None 放行，返回字符串为拦截原因。

        注意：实现可以在放行时【原地修改 args】——例如 python_execute 放行时
        会往 args["code"] 头部注入运行时 open/sqlite guard。调用方（before_tool 钩子）
        应把 args 视为可变的 dict，不要缓存原始 args 做后续比对。
        """
        ...