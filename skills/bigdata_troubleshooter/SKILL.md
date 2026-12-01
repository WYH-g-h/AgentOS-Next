---
name: bigdata_troubleshooter
description: 当用户需要启动 Hadoop、Hive、Spark，或者排查大数据集群故障、查看集群状态时，必须使用此技能。
---

# 大数据集群排障与运维 SOP

## 核心原则
1. 先看进程状态（jps），再查日志。
2. 永远不要直接格式化 NameNode（除非用户强制要求且确认）。
3. 不要随便 kill 进程，以免导致数据丢失。

## 执行流程
1. 接收用户关于集群的提问（如“集群起不来了”、“帮我看看状态”）。
2. 必须第一步调用 `check_cluster_health` 工具，获取 jps 进程快照和 HDFS 状态。
3. 对比标准进程列表：
   - 缺少 `NameNode`：HDFS 主节点挂了。
   - 缺少 `DataNode`：HDFS 从节点挂了。
   - 缺少 `QuorumPeerMain`：Zookeeper 挂了。
   - 缺少 `HiveServer2` / `MetaStore`：Hive 挂了。
   - 缺少 `Master` / `Worker`：Spark 挂了。
4. 如果发现组件缺失，调用 `execute_ssh_command` 去读取对应组件的日志。例如：`tail -n 50 /opt/module/hadoop-3.x.x/logs/hadoop-root-namenode-*.log`。
5. 将查到的报错原因总结给用户，并给出修复建议（例如：`hdfs --daemon start namenode`）。