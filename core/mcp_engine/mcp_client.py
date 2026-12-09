import subprocess
import os
import json
import sys
import atexit
import threading
import concurrent.futures
from config import BASE_DIR,TIME_LIMIT
from core.logger import log

env = os.environ.copy()

from config import SENSITIVE_KEYS
for key in SENSITIVE_KEYS:
    env.pop(key, None)

env["PYTHONIOENCODING"] = "utf-8"
CORE_DIR=os.path.join(BASE_DIR,'core')


class MCPClient:
    def __init__(self):
        self.process=None
        self._lock=threading.Lock()
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.start_server()

    def _recover(self, reason: str):
        try:
            self.shutdown()
        except Exception:
            pass
        self.start_server()
        log.error(f"[MCP Client] 工具执行超时（{TIME_LIMIT}s），已重启 MCP Server")

    def start_server(self):
        project_root = BASE_DIR
        server_script=os.path.join(CORE_DIR,'mcp_engine','mcp_server.py')
        env["PYTHONPATH"] = project_root + os.pathsep + env.get("PYTHONPATH", "")
        log.info(f"[MCP Client] 正在启动子进程: {server_script}")
        self.process= subprocess.Popen(
            [sys.executable,server_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
            env=env,
            cwd = os.path.dirname(CORE_DIR)
        )
        atexit.register(self.shutdown)

    def send_request(self, req_dict, timeout=30):
        if self.process.poll() is not None:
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

mcp_client_instance = MCPClient()
