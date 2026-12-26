# extensions/toolchain/mcp.client.py
import subprocess
import os
import json
import sys
import atexit
import threading
import concurrent.futures

from core.logger import log
from extensions.native.system.paths import PathService
from extensions.native.system.config import TIME_LIMIT, SENSITIVE_KEYS


class MCPClient:
    def __init__(self):
        self.process = None
        self._lock = threading.Lock()
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)

        self.paths = PathService()
        self.base_dir = self.paths.base_dir
        self.server_script = self.paths.mcp_server_script

        self._env = self._build_env()
        self.start_server()

    def _recover(self, reason: str):
        try:
            self.shutdown()
        except Exception:
            pass
        # 重建 executor，避免超时线程永久占用单 worker
        try:
            self._executor.shutdown(wait=False)
        except Exception:
            pass
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.start_server()
        log.error(f"[MCP Client] {reason}，已重启 MCP Server")
        # 清本地工具缓存（子进程重启，工具 schema 可能变）
        try:
            from extensions.toolchain.local_tool_adapter import invalidate_custom_tools_cache
            invalidate_custom_tools_cache()
        except Exception:
            pass

    def _build_env(self) -> dict:
        env = os.environ.copy()
        # 脱敏：子进程不该拿到这些
        for key in SENSITIVE_KEYS:
            env.pop(key, None)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONPATH"] = self.base_dir + os.pathsep + env.get("PYTHONPATH", "")
        # 让子进程的 PathService() 无参构造能复现同一套路径
        env["AGENT_BASE_DIR"] = self.base_dir
        env["AGENT_WORKSPACE_DIR"] = self.paths.workspace_dir
        env["AGENT_TIME_LIMIT"] = str(TIME_LIMIT)
        return env

    def start_server(self):
        log.info(f"[MCP Client] 正在启动子进程: {self.server_script}")
        self.process= subprocess.Popen(
            [sys.executable,self.server_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
            env=self._env,
            cwd = self.base_dir
        )
        atexit.register(self.shutdown)

    def send_request(self, req_dict, timeout=None):
        if timeout is None:
            timeout = TIME_LIMIT
        if self.process is None or self.process.poll() is not None:
            return {"status": "error", "result": "MCP Server 已意外退出，请重启应用"}

        def _do_request():
            with self._lock:
                try:
                    req_str = json.dumps(req_dict, ensure_ascii=False) + "\n"
                    self.process.stdin.write(req_str)
                    self.process.stdin.flush()
                    response_str = self.process.stdout.readline()
                    if not response_str:
                        return {"status": "error", "result": "MCP Server 返回空数据（可能已崩溃）"}
                    while not response_str.strip().startswith("{"):
                        log.warning(f"[警告] 丢弃管道垃圾数据: {response_str.strip()}")
                        response_str = self.process.stdout.readline()
                        if not response_str:
                            return {"status": "error", "result": "MCP Server 管道彻底断裂"}
                    try:
                        return json.loads(response_str)
                    except json.JSONDecodeError:
                        log.warning(f"[警告] 拦截到非 JSON 输出: {response_str.strip()}")
                        return {"status": "error", "result": f"MCP Server 输出格式错误。请检查是否误用了 print。"}
                except Exception as e:
                    return {"status": "error", "result": f"MCP通信异常: {str(e)}"}

        future = self._executor.submit(_do_request)
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            self._recover(f"工具执行超时 {timeout}s")
            return {"status": "error", "result": f"工具执行超时（{timeout}s），已重启 MCP Server"}

    def shutdown(self):
        if self.process and self.process.poll() is None:
            print("[MCP Client] 正在关闭 MCP Server...")
            try:
                self.process.stdin.close()
                self.process.terminate()
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
            except Exception:
                pass

