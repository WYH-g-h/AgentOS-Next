import logging
import sys


def setup_logger(name="AgentOS"):
    logger = logging.getLogger(name)
    # 防止重复添加 handler
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    # 创建格式器 (时间 - 进程名 - 级别 - 消息)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(name)-8s | %(levelname)-5s | %(message)s",
        datefmt="%H:%M:%S"
    )

    # 输出到控制台 (stdout)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger

# 全局单例
log = setup_logger()
