"""
日志配置模块
支持 plain 和 json 两种日志格式
支持控制台和文件输出，文件日志支持按天轮转
"""

import json
import logging
import logging.handlers
from datetime import datetime, timezone
from pathlib import Path
from config.settings import settings


class JsonFormatter(logging.Formatter):
    """JSON 日志格式化器"""

    def format(self, record: logging.LogRecord) -> str:
        log_record = {
            "timestamp": datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            "level": record.levelname,
            "name": record.name,
            "message": record.getMessage(),
        }
        # 添加自定义属性
        if hasattr(record, "props"):
            log_record.update(record.props)
        # 添加异常信息
        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_record, ensure_ascii=False)


def setup_logging(log_to_file: bool = False, log_dir: str = "logs") -> logging.Logger:
    """
    配置日志系统

    Args:
        log_to_file: 是否输出到文件（默认 False，仅控制台）
        log_dir: 日志文件目录（默认 "logs"）

    Returns:
        logging.Logger: 根 logger
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, settings.log_level.upper()))

    # 清除现有 handler
    for h in root_logger.handlers[:]:
        root_logger.removeHandler(h)

    # 控制台 handler
    console_handler = logging.StreamHandler()

    if settings.log_format.lower() == "json":
        console_handler.setFormatter(JsonFormatter())
    else:
        console_handler.setFormatter(logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        ))

    root_logger.addHandler(console_handler)

    # 文件 handler（按天轮转）
    if log_to_file:
        log_path = Path(log_dir)
        log_path.mkdir(exist_ok=True)

        file_handler = logging.handlers.TimedRotatingFileHandler(
            filename=log_path / "bms_ingestor.log",
            when="D",
            interval=1,
            backupCount=7,
            encoding="utf-8"
        )
        file_handler.setLevel(getattr(logging, settings.log_level.upper()))

        if settings.log_format.lower() == "json":
            file_handler.setFormatter(JsonFormatter())
        else:
            file_handler.setFormatter(logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            ))

        root_logger.addHandler(file_handler)

    # 降低第三方库日志级别
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("hpack").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("aiomqtt").setLevel(logging.WARNING)

    return root_logger


def get_logger(name: str) -> logging.Logger:
    """
    获取命名 logger

    Args:
        name: logger 名称

    Returns:
        logging.Logger: 命名 logger
    """
    return logging.getLogger(name)
