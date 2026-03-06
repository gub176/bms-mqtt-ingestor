#!/usr/bin/env python3
"""
BMS MQTT Ingestor - 模块化异步版本
支持单体电芯电压、SOC、温度数组字段（动态解析）。
"""

import asyncio
import logging
import signal
import sys

# ==================== Windows 事件循环策略 ====================
if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# ==================== 导入模块 ====================
from config.settings import settings
from utils.logging import setup_logging
from core.alert_detector import AlertDetector
from core.batch_worker import BatchWorker, MetricsCollector
from core.mqtt_client import MqttClientTask, MqttMessageHandler
from api.metrics import MetricsService

# ==================== 初始化 ====================
logger: logging.Logger = None


async def shutdown(
    tasks: list,
    http_client,
    metrics_service: MetricsService,
) -> None:
    """
    优雅关闭

    Args:
        tasks: 运行中的任务列表
        http_client: HTTP 客户端
        metrics_service: 监控服务
    """
    logger.info("Shutting down...")

    # 取消所有任务
    for task in tasks:
        task.cancel()

    # 等待任务完成
    await asyncio.sleep(0.5)

    # 关闭 HTTP 客户端
    if http_client:
        await http_client.aclose()

    # 停止监控服务
    if metrics_service:
        await metrics_service.stop()


async def main() -> None:
    """主入口函数"""
    global logger
    logger = setup_logging(
        log_to_file=settings.log_to_file,
        log_dir=settings.log_dir
    )
    logger.info("Starting BMS MQTT Ingestor (modular async version)")

    # 初始化组件
    data_queue: asyncio.Queue = asyncio.Queue(maxsize=settings.queue_maxsize)
    metrics = MetricsCollector()
    alert_detector = AlertDetector(settings.alert_signal_map)

    # 创建 HTTP 客户端
    import httpx
    http_client = httpx.AsyncClient(timeout=30.0)

    # 加载活跃告警
    await alert_detector.load_active_alerts(http_client)

    # 初始化批处理 Worker
    batch_worker = BatchWorker(data_queue, metrics, alert_detector)

    # 初始化 MQTT 消息处理器和客户端
    mqtt_handler = MqttMessageHandler(data_queue, metrics, alert_detector)
    mqtt_client_task = MqttClientTask(mqtt_handler)

    # 初始化监控服务
    metrics_service = MetricsService(metrics, data_queue)

    # 创建任务
    tasks = [
        asyncio.create_task(batch_worker.run(http_client), name="batch_worker"),
        asyncio.create_task(mqtt_client_task.run(), name="mqtt_client"),
        asyncio.create_task(metrics_service.run_forever(), name="metrics_server"),
    ]

    # 信号处理（仅 Unix）
    if sys.platform != 'win32':
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(
                sig,
                lambda: asyncio.create_task(
                    shutdown(tasks, http_client, metrics_service)
                )
            )

    try:
        await asyncio.gather(*tasks, return_exceptions=True)
    except asyncio.CancelledError:
        logger.info("Main task cancelled")
    finally:
        # 确保资源清理
        await shutdown(tasks, http_client, metrics_service)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nReceived keyboard interrupt, exiting.")
