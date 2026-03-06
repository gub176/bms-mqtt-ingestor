"""
批处理 Worker 模块
负责从队列消费数据并批量写入 Supabase
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

from config.settings import settings
from core.alert_detector import AlertDetector
from models.schemas import QueueItem, Alert, AlertUpdate

logger = logging.getLogger("bms_ingestor.batch_worker")


class MetricsCollector:
    """指标收集器"""

    def __init__(self):
        self._lock = asyncio.Lock()
        self._stats: Dict[str, Any] = {
            "messages_received_total": 0,
            "messages_processed_total": 0,
            "messages_dropped_total": 0,
            "telemetry_received": 0,
            "status_received": 0,
            "alerts_generated": 0,
            "alerts_updated": 0,
            "offline_events": 0,
            "device_online_events": 0,
            "device_offline_events": 0,
            "batch_flushes": 0,
            "supabase_errors": 0,
            "json_errors": 0,
            "queue_size": 0,
            "batch_telemetry": 0,
            "batch_status": 0,
            "batch_alerts": 0,
            "batch_offline_events": 0,
            "last_message_time": None,
        }

    async def inc(self, key: str, value: int = 1) -> None:
        """增加指标值"""
        async with self._lock:
            if key in self._stats:
                self._stats[key] += value
            else:
                self._stats[key] = value

    async def set(self, key: str, value: Any) -> None:
        """设置指标值"""
        async with self._lock:
            self._stats[key] = value

    async def get_stats(self) -> Dict[str, Any]:
        """获取所有指标"""
        async with self._lock:
            return self._stats.copy()

    async def update(self, updates: Dict[str, Any]) -> None:
        """批量更新指标"""
        async with self._lock:
            for key, value in updates.items():
                if key in self._stats:
                    self._stats[key] = value


class BatchWorker:
    """
    批处理 Worker

    功能：
    - 从队列消费数据
    - 批量写入 Supabase
    - 错误重试和回滚
    """

    def __init__(
        self,
        queue: asyncio.Queue,
        metrics: MetricsCollector,
        alert_detector: AlertDetector,
    ):
        """
        初始化批处理 Worker

        Args:
            queue: 数据队列
            metrics: 指标收集器
            alert_detector: 告警检测器
        """
        self.queue = queue
        self.metrics = metrics
        self.alert_detector = alert_detector
        self._running = False

    async def run(self, client: httpx.AsyncClient) -> None:
        """
        运行批处理 Worker

        Args:
            client: HTTP 客户端
        """
        self._running = True
        logger.info("Batch worker started")

        # 批次数据
        telemetry_batch: List[Dict] = []
        status_batch: List[Dict] = []
        alert_insert_batch: List[Dict] = []
        alert_update_list: List[Dict] = []
        offline_event_batch: List[Dict] = []
        device_updates: Dict[str, Dict[str, Any]] = {}

        last_flush = asyncio.get_event_loop().time()

        while self._running:
            try:
                # 等待队列数据或超时
                item: Optional[QueueItem] = None
                try:
                    item = await asyncio.wait_for(
                        self.queue.get(), timeout=settings.batch_timeout
                    )
                except asyncio.TimeoutError:
                    pass

                if item:
                    await self.metrics.inc("messages_processed_total")
                    await self._process_item(item, telemetry_batch, status_batch,
                                             alert_insert_batch, alert_update_list,
                                             offline_event_batch, device_updates)

                # 检查是否需要刷新
                now = asyncio.get_event_loop().time()
                force_flush = (now - last_flush) >= settings.batch_timeout

                should_flush = (
                    force_flush or
                    (item is None and (
                        telemetry_batch or status_batch or
                        alert_insert_batch or alert_update_list or
                        offline_event_batch or device_updates
                    ))
                )

                size_ok = (
                    len(telemetry_batch) >= settings.batch_size or
                    len(status_batch) >= settings.batch_size or
                    len(alert_insert_batch) >= settings.batch_size or
                    len(offline_event_batch) >= settings.batch_size or
                    len(device_updates) >= 10
                )

                if should_flush or size_ok:
                    await self._flush(
                        client=client,
                        telemetry_batch=telemetry_batch,
                        status_batch=status_batch,
                        alert_insert_batch=alert_insert_batch,
                        alert_update_list=alert_update_list,
                        offline_event_batch=offline_event_batch,
                        device_updates=device_updates,
                    )
                    telemetry_batch.clear()
                    status_batch.clear()
                    alert_insert_batch.clear()
                    alert_update_list.clear()
                    offline_event_batch.clear()
                    device_updates.clear()
                    last_flush = now
                    await self.metrics.inc("batch_flushes")

                await self.metrics.set("queue_size", self.queue.qsize())

                # 空队列时短暂休眠
                if item is None and not any([
                    telemetry_batch, status_batch, alert_insert_batch,
                    alert_update_list, offline_event_batch, device_updates
                ]):
                    await asyncio.sleep(0.1)

            except asyncio.CancelledError:
                logger.info("Batch worker cancelled")
                break
            except Exception as e:
                logger.error(f"Batch worker error: {e}", exc_info=True)
                await self.metrics.inc("supabase_errors")
                await asyncio.sleep(1)

    async def _process_item(
        self,
        item: QueueItem,
        telemetry_batch: List,
        status_batch: List,
        alert_insert_batch: List,
        alert_update_list: List,
        offline_event_batch: List,
        device_updates: Dict,
    ) -> None:
        """处理队列项"""
        if item.op_type == 'telemetry':
            telemetry_batch.append(item.data)
            await self.metrics.inc("telemetry_received")
        elif item.op_type == 'status':
            status_batch.append(item.data)
            await self.metrics.inc("status_received")
        elif item.op_type == 'alert':
            alert_insert_batch.append(item.data)
        elif item.op_type == 'alert_update':
            alert_update_list.append(item.data)
        elif item.op_type == 'offline_event':
            offline_event_batch.append(item.data)
            await self.metrics.inc("offline_events")
        elif item.op_type == 'device_online':
            dev_id = item.data['device_id']
            last_online = item.data['timestamp'].isoformat().replace('+00:00', 'Z')
            device_updates[dev_id] = {
                'last_online': last_online,
                'status': 'online'
            }
            await self.metrics.inc("device_online_events")
            logger.debug(f"Device online: {dev_id}")
        elif item.op_type == 'device_offline':
            dev_id = item.data['device_id']
            last_offline = item.data['timestamp'].isoformat().replace('+00:00', 'Z')
            device_updates[dev_id] = {
                'last_offline': last_offline,
                'status': 'offline'
            }
            await self.metrics.inc("device_offline_events")
            logger.debug(f"Device offline: {dev_id}")

    async def _flush(
        self,
        client: httpx.AsyncClient,
        telemetry_batch: List[Dict],
        status_batch: List[Dict],
        alert_insert_batch: List[Dict],
        alert_update_list: List[Dict],
        offline_event_batch: List[Dict],
        device_updates: Dict[str, Dict[str, Any]],
    ) -> None:
        """刷新批次数据到 Supabase"""
        tasks: List[asyncio.Coroutine] = []
        insert_keys: List[Tuple[str, str]] = []
        update_keys: List[Tuple[str, str]] = []

        headers = {
            "apikey": settings.supabase_key,
            "Authorization": f"Bearer {settings.supabase_key}"
        }

        # 构建遥测写入任务
        if telemetry_batch:
            tasks.append(client.post(
                f"{settings.supabase_rest_url}/telemetry",
                json=telemetry_batch,
                headers=headers
            ))
            await self.metrics.inc("batch_telemetry", len(telemetry_batch))

        # 构建状态写入任务
        if status_batch:
            tasks.append(client.post(
                f"{settings.supabase_rest_url}/status",
                json=status_batch,
                headers=headers
            ))
            await self.metrics.inc("batch_status", len(status_batch))

        # 构建告警插入任务
        if alert_insert_batch:
            for alert in alert_insert_batch:
                insert_keys.append((alert["device_id"], alert["alert_type"]))
            tasks.append(client.post(
                f"{settings.supabase_rest_url}/alerts",
                json=alert_insert_batch,
                headers=headers
            ))
            await self.metrics.inc("batch_alerts", len(alert_insert_batch))

        # 构建告警更新任务
        if alert_update_list:
            for upd in alert_update_list:
                update_keys.append((upd["device_id"], upd["alert_type"]))
                tasks.append(client.patch(
                    f"{settings.supabase_rest_url}/alerts",
                    json={"end_time": upd["end_time"]},
                    params={
                        "device_id": f"eq.{upd['device_id']}",
                        "alert_type": f"eq.{upd['alert_type']}",
                        "end_time": "is.null"
                    },
                    headers=headers
                ))

        # 构建离线事件写入任务
        if offline_event_batch:
            tasks.append(client.post(
                f"{settings.supabase_rest_url}/offline_events",
                json=offline_event_batch,
                headers=headers
            ))
            await self.metrics.inc("batch_offline_events", len(offline_event_batch))

        # 构建设备状态更新任务
        for dev_id, updates in device_updates.items():
            tasks.append(client.patch(
                f"{settings.supabase_rest_url}/devices",
                json=updates,
                params={"device_id": f"eq.{dev_id}"},
                headers=headers
            ))

        if not tasks:
            return

        # 执行所有任务
        try:
            responses = await asyncio.gather(*tasks, return_exceptions=True)
            idx = 0

            # 处理告警插入响应
            if alert_insert_batch:
                resp = responses[idx]
                if self._is_error_response(resp):
                    for dev_id, alert_type in insert_keys:
                        await self.alert_detector.mark_inactive(dev_id, alert_type)
                    logger.error(
                        f"Alert insert failed, rolled back cache for {len(insert_keys)} alerts"
                    )
                    await self.metrics.inc("supabase_errors")
                idx += 1

            # 处理告警更新响应
            for j, (dev_id, alert_type) in enumerate(update_keys):
                resp = responses[idx + j]
                if not self._is_error_response(resp):
                    await self.alert_detector.mark_inactive(dev_id, alert_type)
                    logger.debug(
                        f"Alert update success, removed from cache: {dev_id} {alert_type}"
                    )
                else:
                    logger.error(f"Alert update failed for {dev_id} {alert_type}: {resp}")
                    await self.metrics.inc("supabase_errors")

            logger.debug("Batch flushed successfully")

        except Exception as e:
            logger.error(f"Supabase batch error: {e}", exc_info=True)
            await self.metrics.inc("supabase_errors")
            # 回滚告警缓存
            for dev_id, alert_type in insert_keys:
                await self.alert_detector.mark_inactive(dev_id, alert_type)

    def _is_error_response(self, resp: Any) -> bool:
        """检查响应是否为错误"""
        if isinstance(resp, Exception):
            return True
        if hasattr(resp, 'status_code') and resp.status_code >= 400:
            return True
        return False

    def stop(self) -> None:
        """停止 Worker"""
        self._running = False
