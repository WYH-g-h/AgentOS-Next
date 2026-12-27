from typing import Protocol, runtime_checkable


@runtime_checkable
class SandboxProtocol(Protocol):
    def confine(self, tool_name: str, args: dict) -> str | None:
        """
        返回 None 放行，返回字符串为拦截原因。

        注意：实现可以在放行时【原地修改 args】——例如 python_execute 放行时
        会往 args["code"] 头部注入运行时 open/sqlite guard；fs_* 放行时会把
        相对路径改写为绝对路径。调用方应把 args 视为可变的 dict。
        """
        ...

    def check_path(self, path: str, mode: str = "read") -> str | None:
        """
        路径权限校验。
        :param path: 绝对路径
        :param mode: 'read' 或 'write'
        返回 None 放行，返回字符串为拦截原因。
        """
        ...
