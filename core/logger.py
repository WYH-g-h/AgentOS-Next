# core/logger.py
import logging
import os
import sys
from logging.handlers import RotatingFileHandler


def setup_logger(name="AgentOS"):
    logger = logging.getLogger(name)
    # 防止重复添加 handler
    if logger.handlers:
        return logger

    # ---- 级别：env AGENT_LOG_LEVEL（默认 INFO） ----
    level_name = os.environ.get("AGENT_LOG_LEVEL", "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    logger.setLevel(level)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(name)-8s | %(levelname)-5s | %(message)s",
        datefmt="%H:%M:%S"
    )

    # ---- 控制台 handler（始终有） ----
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # ---- 可选文件 handler：env AGENT_LOG_FILE（设了才加） ----
    log_file = os.environ.get("AGENT_LOG_FILE", "").strip()
    if log_file:
        try:
            log_dir = os.path.dirname(os.path.abspath(log_file))
            if log_dir:
                os.makedirs(log_dir, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        except Exception as e:
            # 文件 handler 构造失败不影响控制台输出
            logger.warning(f"⚠️ [Logger] 无法创建文件日志 {log_file}: {e}")

    return logger


# 全局单例
log = setup_logger()
