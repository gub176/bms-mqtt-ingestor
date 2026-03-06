"""
告警检测器模块
基于位图的告警状态追踪，支持告警去重
"""

import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Set, Tuple

import httpx

from config.settings import settings
from models.schemas import Alert

logger = logging.getLogger("bms_ingestor.alert_detector")


class AlertDetector:
    """
    告警检测器

    功能：
    - 解析告警信号的位图
    - 追踪活跃告警状态
    - 支持告警插入和更新
    """

    def __init__(self, signal_map: Dict[str, Any] = None):
        """
        初始化告警检测器

        Args:
            signal_map: 告警信号映射表
        """
        self.signal_map = signal_map or settings.alert_signal_map
        self.last_state: Dict[str, Dict[str, int]] = defaultdict(dict)
        self._active_alerts: Set[Tuple[str, str]] = set()
        self._lock = asyncio.Lock()
        logger.debug("AlertDetector initialized")

    async def load_active_alerts(self, client: httpx.AsyncClient) -> int:
        """
        从数据库加载活跃告警

        Args:
            client: HTTP 客户端

        Returns:
            加载的告警数量
        """
        # 如果 Supabase 密钥为空，跳过加载
        if not settings.supabase_key:
            logger.warning("Supabase key not configured, skipping active alerts load")
            return 0

        try:
            resp = await client.get(
                f"{settings.supabase_rest_url}/alerts",
                params={"end_time": "is.null"},
                headers={
                    "apikey": settings.supabase_key,
                    "Authorization": f"Bearer {settings.supabase_key}"
                }
            )
            if resp.status_code == 200:
                records = resp.json()
                async with self._lock:
                    for rec in records:
                        self._active_alerts.add((rec["device_id"], rec["alert_type"]))
                count = len(records)
                logger.info(f"Loaded {count} active alerts from database")
                return count
            else:
                logger.error(f"Failed to load active alerts: {resp.status_code}")
                return 0
        except Exception as e:
            logger.error(f"Error loading active alerts: {e}")
            return 0

    async def is_active(self, device_id: str, alert_type: str) -> bool:
        """
        检查告警是否活跃

        Args:
            device_id: 设备 ID
            alert_type: 告警类型

        Returns:
            告警是否活跃
        """
        async with self._lock:
            return (device_id, alert_type) in self._active_alerts

    async def mark_active(self, device_id: str, alert_type: str) -> None:
        """
        标记告警为活跃

        Args:
            device_id: 设备 ID
            alert_type: 告警类型
        """
        async with self._lock:
            self._active_alerts.add((device_id, alert_type))

    async def mark_inactive(self, device_id: str, alert_type: str) -> None:
        """
        标记告警为非活跃

        Args:
            device_id: 设备 ID
            alert_type: 告警类型
        """
        async with self._lock:
            self._active_alerts.discard((device_id, alert_type))

    async def get_active_alerts_count(self) -> int:
        """
        获取活跃告警数量

        Returns:
            活跃告警数量
        """
        async with self._lock:
            return len(self._active_alerts)

    async def process(
        self, device_id: str, timestamp: datetime, status_data: Dict[str, int]
    ) -> Tuple[List[Alert], List[Dict[str, str]]]:
        """
        处理状态数据，检测告警变化

        Args:
            device_id: 设备 ID
            timestamp: 时间戳
            status_data: 状态数据

        Returns:
            (告警插入列表，告警更新列表)
        """
        alerts_insert: List[Alert] = []
        alerts_update: List[Dict[str, str]] = []

        for signal_id, current_val in status_data.items():
            if signal_id not in self.signal_map:
                continue

            # 线程安全地读取 last_state
            async with self._lock:
                prev_val = self.last_state[device_id].get(signal_id, 0)

            if prev_val == current_val:
                continue

            changed_bits = prev_val ^ current_val
            alert_def = self.signal_map[signal_id]

            for bit_pos, bit_name in alert_def.get("bit_map", {}).items():
                bit_mask = 1 << int(bit_pos)
                if changed_bits & bit_mask:
                    bit_prev = (prev_val >> int(bit_pos)) & 1
                    bit_curr = (current_val >> int(bit_pos)) & 1

                    if bit_prev == 0 and bit_curr == 1:
                        # 告警触发
                        if await self.is_active(device_id, bit_name):
                            logger.debug(
                                f"Alert {bit_name} for {device_id} already active, skipping insert"
                            )
                            continue

                        alert = Alert(
                            device_id=device_id,
                            alert_type=bit_name,
                            severity=alert_def["severity"],
                            start_time=timestamp.isoformat().replace('+00:00', 'Z'),
                            end_time=None,
                        )
                        alerts_insert.append(alert)
                        await self.mark_active(device_id, bit_name)
                        logger.debug(f"Alert insert: {alert}")

                    elif bit_prev == 1 and bit_curr == 0:
                        # 告警恢复
                        alert_update = {
                            "device_id": device_id,
                            "alert_type": bit_name,
                            "end_time": timestamp.isoformat().replace('+00:00', 'Z')
                        }
                        alerts_update.append(alert_update)
                        logger.debug(f"Alert update: {alert_update}")

            # 线程安全地更新 last_state
            async with self._lock:
                self.last_state[device_id][signal_id] = current_val

        return alerts_insert, alerts_update
