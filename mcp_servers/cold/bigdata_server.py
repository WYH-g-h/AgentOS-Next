import paramiko
import sys

# 建议在 config.py 里配置，或者直接从环境变量读
VM_HOST = "192.168.x.x"  # 替换为你的虚拟机IP
VM_USER = "root"
VM_PASS = "123"

'''

def execute_ssh_command(command: str) -> str:
    """
    在远程 CentOS7 虚拟机上执行 Linux 命令或大数据组件命令（如 jps, hdfs, hive, spark 等）。
    当需要启动集群、查看状态或执行 SQL 时使用此工具。

    :param command: 要执行的 Linux 命令，例如 'jps' 或 'hdfs dfs -ls /'
    """
    print(f"  -> [大数据集群] 正在执行命令: {command}", file=sys.stderr)
    try:
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(VM_HOST, username=VM_USER, password=VM_PASS, timeout=10)

        stdin, stdout, stderr = ssh.exec_command(command)
        output = stdout.read().decode('utf-8')
        error = stderr.read().decode('utf-8')
        ssh.close()

        if error:
            return f"⚠️ 命令执行有警告/报错:\n{error}\n\n标准输出:\n{output}"
        return f"✅ 命令执行成功:\n{output}" if output else "✅ 命令执行成功（无输出）。"
    except Exception as e:
        return f"❌ SSH 连接或执行失败: {e}"


def check_cluster_health() -> str:
    """
    一键检查大数据集群核心组件的健康状态。
    执行 jps 查看进程，并检查 HDFS、Spark 等状态。
    """
    print("  -> [大数据集群] 正在巡检集群健康度...", file=sys.stderr)
    # 这里把多个命令拼起来，用 ; 分隔
    cmd = "source /etc/profile; jps; echo '---HDFS---'; hdfs dfs -df -h /; echo '---SPARK---'; spark-submit --version 2>&1 | head -n 3"
    return execute_ssh_command(cmd)
    
'''