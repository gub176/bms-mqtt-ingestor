"""
MQTT 客户端模块
负责 MQTT 连接、订阅和消息处理
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import aiomqtt
from aiomqtt import Client as MqttClient, TLSParameters

from config.settings import settings
from core.alert_detector import AlertDetector
from models.schemas import QueueItem, Alert

logger = logging.getLogger("bms_ingestor.mqtt_client")


class MqttMessageHandler:
    """
    MQTT 消息处理器

    处理的消息类型：
    - msgType 100: 登录请求
    - msgType 200: 心跳请求
    - msgType 300: 遥测数据
    - msgType 310: 遥信数据
    - will: 离线事件
    """

    # 遥信信号 ID 映射
    STATUS_FIELD_MAP = {
        "TS001": "operation_status",
        "TS002": "charge_discharge_status",
        "TS003": "grid_connection_status",
        "TS004": "main_contactor_status",
        "TS005": "emergency_stop_status",
        "TS006": "battery_balancing_status"
    }

    def __init__(
        self,
        queue: asyncio.Queue,
        metrics_collector,
        alert_detector: AlertDetector,
    ):
        """
        初始化消息处理器

        Args:
            queue: 数据队列
            metrics_collector: 指标收集器
            alert_detector: 告警检测器
        """
        self.queue = queue
        self.metrics = metrics_collector
        self.alert_detector = alert_detector

    async def handle_message(
        self,
        mqtt_client: MqttClient,
        topic: str,
        payload: bytes,
    ) -> None:
        """
        处理 MQTT 消息

        Args:
            mqtt_client: MQTT 客户端
            topic: 消息主题
            payload: 消息内容
        """
        await self.metrics.inc("messages_received_total")
        await self.metrics.set("last_message_time", asyncio.get_event_loop().time())

        # 解析 payload
        try:
            payload_str = payload.decode('utf-8')
            data = json.loads(payload_str)
        except json.JSONDecodeError:
            logger.error(
                "Invalid JSON payload",
                extra={"props": {"topic": topic, "payload": payload[:500].decode('utf-8', errors='ignore')}}
            )
            await self.metrics.inc("json_errors")
            return
        except UnicodeDecodeError:
            logger.error(
                "Payload not valid UTF-8",
                extra={"props": {"topic": topic}}
            )
            await self.metrics.inc("json_errors")
            return

        # 验证必填字段
        dev_id = data.get("devId")
        timestamp_str = data.get("timestamp")
        if not dev_id or not timestamp_str:
            logger.warning(
                "Missing devId or timestamp",
                extra={"props": {"topic": topic, "data": data}}
            )
            return

        # 解析时间戳
        timestamp = self._parse_timestamp(timestamp_str)
        received_at = datetime.now(timezone.utc)

        # 处理 will 消息（离线事件）
        if topic.endswith("/will"):
            await self._handle_will_message(dev_id, timestamp, received_at, data)
            return

        # 验证 msgType
        msg_type = data.get("msgType")
        if msg_type is None:
            logger.warning(
                "Missing msgType",
                extra={"props": {"topic": topic, "devId": dev_id}}
            )
            return

        # 根据 msgType 处理
        if msg_type == 100:  # 登录
            await self._handle_login(mqtt_client, dev_id, data, timestamp)
        elif msg_type == 200:  # 心跳
            await self._handle_heartbeat(dev_id, timestamp)
        elif msg_type == 300:  # 遥测
            await self._handle_telemetry(dev_id, timestamp, received_at, data)
        elif msg_type == 310:  # 遥信
            await self._handle_status(dev_id, timestamp, received_at, data)
        else:
            logger.debug(f"Unhandled msgType {msg_type} from {dev_id}")

    def _parse_timestamp(self, timestamp_str: str) -> datetime:
        """解析时间戳字符串"""
        try:
            if timestamp_str.endswith('Z'):
                timestamp_str = timestamp_str[:-1] + '+00:00'
            timestamp = datetime.fromisoformat(timestamp_str)
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            return timestamp
        except Exception:
            logger.warning(f"Invalid timestamp: {timestamp_str}, using current UTC time")
            return datetime.now(timezone.utc)

    async def _handle_will_message(
        self,
        dev_id: str,
        timestamp: datetime,
        received_at: datetime,
        data: Dict[str, Any],
    ) -> None:
        """处理 will 消息（离线事件）"""
        reason = data.get("reason", "unknown")
        try:
            await self.queue.put(QueueItem("offline_event", {
                "device_id": dev_id,
                "timestamp": timestamp.isoformat().replace('+00:00', 'Z'),
                "reason": reason,
                "created_at": received_at.isoformat().replace('+00:00', 'Z')
            }))
            await self.queue.put(QueueItem("device_offline", {
                "device_id": dev_id,
                "timestamp": timestamp
            }))
            logger.info(f"Device offline event queued: {dev_id}, reason={reason}")
        except asyncio.QueueFull:
            logger.error(f"Queue full, dropping offline event for {dev_id}")
            await self.metrics.inc("messages_dropped_total")

    async def _handle_login(
        self,
        mqtt_client: MqttClient,
        dev_id: str,
        data: Dict[str, Any],
        timestamp: datetime,
    ) -> None:
        """处理登录请求"""
        # queue device online 事件
        try:
            await self.queue.put(QueueItem("device_online", {
                "device_id": dev_id,
                "timestamp": timestamp
            }))
            logger.debug(f"Device online queued: {dev_id}")
        except asyncio.QueueFull:
            logger.error(f"Queue full, dropping device online update for {dev_id}")
            await self.metrics.inc("messages_dropped_total")

        # 发布登录响应
        await self._publish_login_response(mqtt_client, dev_id, timestamp, data.get("seqNo"))

    async def _handle_heartbeat(
        self,
        dev_id: str,
        timestamp: datetime,
    ) -> None:
        """处理心跳请求"""
        try:
            await self.queue.put(QueueItem("device_online", {
                "device_id": dev_id,
                "timestamp": timestamp
            }))
            logger.debug(f"Device online queued (heartbeat): {dev_id}")
        except asyncio.QueueFull:
            logger.error(f"Queue full, dropping device online update for {dev_id}")
            await self.metrics.inc("messages_dropped_total")

    async def _handle_telemetry(
        self,
        dev_id: str,
        timestamp: datetime,
        received_at: datetime,
        data: Dict[str, Any],
    ) -> None:
        """处理遥测数据"""
        telemetry_data = data.get("data")
        if not telemetry_data or not isinstance(telemetry_data, dict):
            return

        # 构建基础遥测记录
        telemetry_record = {
            "device_id": dev_id,
            "timestamp": timestamp.isoformat().replace('+00:00', 'Z'),
            "received_at": received_at.isoformat().replace('+00:00', 'Z'),
        }

        # 解析数组字段
        array_values = {
            field: {}
            for field in settings.telemetry_array_prefix_map.values()
        }
        matched_keys = set()

        for key, value in telemetry_data.items():
            if not isinstance(key, str) or not isinstance(value, (int, float)):
                continue
            for prefix, field in settings.telemetry_array_prefix_map.items():
                if key.startswith(prefix):
                    matched_keys.add(key)
                    try:
                        idx_str = key[-2:]  # 取最后两位作为序号
                        idx = int(idx_str)
                        array_values[field][idx] = value
                    except (ValueError, IndexError):
                        logger.debug(f"Invalid index in key {key}")
                    break

        # 将数组字典转换为列表
        for field, values_dict in array_values.items():
            if values_dict:
                max_idx = max(values_dict.keys())
                arr = [0] * max_idx
                for idx, val in values_dict.items():
                    arr[idx - 1] = val
                telemetry_record[field] = arr

        # 过滤已提取的字段
        filtered_data = {
            k: v for k, v in telemetry_data.items() if k not in matched_keys
        }
        telemetry_record["data"] = filtered_data

        # 放入队列
        try:
            await self.queue.put(QueueItem("telemetry", telemetry_record))
            logger.debug(
                f"Telemetry queued: {dev_id}, data keys={list(filtered_data.keys())}"
            )
        except asyncio.QueueFull:
            logger.error(f"Queue full, dropping telemetry for {dev_id}")
            await self.metrics.inc("messages_dropped_total")

    async def _handle_status(
        self,
        dev_id: str,
        timestamp: datetime,
        received_at: datetime,
        data: Dict[str, Any],
    ) -> None:
        """处理遥信数据"""
        status_data = data.get("data")
        if not status_data or not isinstance(status_data, dict):
            return

        # 构建状态记录
        status_record = {
            "device_id": dev_id,
            "timestamp": timestamp.isoformat().replace('+00:00', 'Z'),
            "received_at": received_at.isoformat().replace('+00:00', 'Z')
        }

        # 映射字段
        for signal_id, db_field in self.STATUS_FIELD_MAP.items():
            if signal_id in status_data:
                status_record[db_field] = status_data[signal_id]

        # 放入队列
        try:
            await self.queue.put(QueueItem("status", status_record))
            logger.debug(f"Status queued: {dev_id}, values={status_record}")
        except asyncio.QueueFull:
            logger.error(f"Queue full, dropping status for {dev_id}")
            await self.metrics.inc("messages_dropped_total")

        # 处理告警
        alerts_insert, alerts_update = await self.alert_detector.process(
            dev_id, timestamp, status_data
        )

        # 放入告警队列
        for alert in alerts_insert:
            try:
                await self.queue.put(QueueItem("alert", alert.to_dict()))
                await self.metrics.inc("alerts_generated")
                logger.debug(
                    f"Alert insert queued: {alert.alert_type} for {dev_id}"
                )
            except asyncio.QueueFull:
                logger.error(f"Queue full, dropping alert insert for {dev_id}")
                await self.metrics.inc("messages_dropped_total")

        for update in alerts_update:
            try:
                await self.queue.put(QueueItem("alert_update", update))
                await self.metrics.inc("alerts_updated")
                logger.debug(f"Alert update queued: {update['alert_type']} for {dev_id}")
            except asyncio.QueueFull:
                logger.error(f"Queue full, dropping alert update for {dev_id}")
                await self.metrics.inc("messages_dropped_total")

    async def _publish_login_response(
        self,
        mqtt_client: MqttClient,
        dev_id: str,
        req_timestamp: datetime,
        seq_no: Optional[int] = None,
    ) -> None:
        """
        发布登录响应

        Args:
            mqtt_client: MQTT 客户端
            dev_id: 设备 ID
            req_timestamp: 请求时间戳
            seq_no: 序列号
        """
        current_time = datetime.now(timezone.utc)
        payload = {
            "msgType": 101,
            "devId": dev_id,
            "timestamp": current_time.isoformat().replace('+00:00', 'Z'),
            "data": {
                "result": 1,
                "heartbeat_interval": settings.heartbeat_interval
            }
        }
        if seq_no is not None:
            payload["seqNo"] = seq_no

        topic = f"ess/bms/{dev_id}/down"
        try:
            await mqtt_client.publish(topic, json.dumps(payload), qos=1)
            logger.debug(f"Login response published to {topic}")
        except Exception as e:
            logger.error(f"Error publishing login response: {e}")


class MqttClientTask:
    """
    MQTT 客户端任务

    负责：
    - 连接 MQTT Broker
    - 订阅主题
    - 接收消息并分发
    """

    def __init__(
        self,
        handler: MqttMessageHandler,
    ):
        """
        初始化 MQTT 客户端任务

        Args:
            handler: 消息处理器
        """
        self.handler = handler
        self._running = False

    async def run(self) -> None:
        """运行 MQTT 客户端任务"""
        self._running = True
        reconnect_interval = 5

        while self._running:
            try:
                # 配置 TLS
                if settings.mqtt_tls_enable:
                    tls_params = TLSParameters()
                else:
                    tls_params = None

                # 生成唯一的 client_id，避免因重复导致 broker 断开连接
                client_id = f"{settings.mqtt_client_id}_{uuid.uuid4().hex[:8]}"

                async with MqttClient(
                    hostname=settings.mqtt_broker_host,
                    port=settings.mqtt_broker_port,
                    username=settings.mqtt_username,
                    password=settings.mqtt_password,
                    tls_params=tls_params,
                    identifier=client_id,
                    keepalive=30,
                ) as client:
                    logger.info(
                        f"Connected to MQTT broker "
                        f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port}"
                    )

                    # 订阅主题
                    topics = ["ess/bms/+/up", "ess/bms/+/will"]
                    for topic in topics:
                        await client.subscribe(topic, qos=1)
                        logger.info(f"Subscribed to {topic}")

                    # 处理消息
                    async for message in client.messages:
                        await self.handler.handle_message(
                            client,
                            str(message.topic),
                            message.payload,
                        )

            except aiomqtt.MqttError as e:
                logger.error(
                    f"MQTT connection lost: {e}. "
                    f"Reconnecting in {reconnect_interval}s..."
                )
                await asyncio.sleep(reconnect_interval)
            except asyncio.CancelledError:
                logger.info("MQTT client task cancelled")
                break
            except Exception as e:
                logger.error(f"Unexpected MQTT error: {e}", exc_info=True)
                await asyncio.sleep(reconnect_interval)

    def stop(self) -> None:
        """停止客户端任务"""
        self._running = False
