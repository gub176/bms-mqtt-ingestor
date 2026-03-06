"""
数据模型定义模块
使用 Python dataclass 定义数据结构
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class QueueItem:
    """队列项"""
    op_type: str
    data: Any


@dataclass
class TelemetryRecord:
    """遥测记录"""
    device_id: str
    timestamp: str
    received_at: str
    data: Dict[str, Any] = field(default_factory=dict)
    cell_voltages: List[float] = field(default_factory=list)
    cell_socs: List[float] = field(default_factory=list)
    cell_temperatures: List[float] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        result = {
            "device_id": self.device_id,
            "timestamp": self.timestamp,
            "received_at": self.received_at,
        }
        if self.cell_voltages:
            result["cell_voltages"] = self.cell_voltages
        if self.cell_socs:
            result["cell_socs"] = self.cell_socs
        if self.cell_temperatures:
            result["cell_temperatures"] = self.cell_temperatures
        if self.data:
            result["data"] = self.data
        return result


@dataclass
class StatusRecord:
    """遥信记录"""
    device_id: str
    timestamp: str
    received_at: str
    operation_status: Optional[int] = None
    charge_discharge_status: Optional[int] = None
    grid_connection_status: Optional[int] = None
    main_contactor_status: Optional[int] = None
    emergency_stop_status: Optional[int] = None
    battery_balancing_status: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        result = {
            "device_id": self.device_id,
            "timestamp": self.timestamp,
            "received_at": self.received_at,
        }
        for field_name in [
            "operation_status", "charge_discharge_status",
            "grid_connection_status", "main_contactor_status",
            "emergency_stop_status", "battery_balancing_status"
        ]:
            value = getattr(self, field_name)
            if value is not None:
                result[field_name] = value
        return result


@dataclass
class Alert:
    """告警记录"""
    device_id: str
    alert_type: str
    severity: int
    start_time: str
    end_time: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "device_id": self.device_id,
            "alert_type": self.alert_type,
            "severity": self.severity,
            "start_time": self.start_time,
            "end_time": self.end_time,
        }


@dataclass
class AlertUpdate:
    """告警更新记录"""
    device_id: str
    alert_type: str
    end_time: str

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "device_id": self.device_id,
            "alert_type": self.alert_type,
            "end_time": self.end_time,
        }


@dataclass
class OfflineEvent:
    """设备离线事件"""
    device_id: str
    timestamp: str
    reason: str
    created_at: str

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "device_id": self.device_id,
            "timestamp": self.timestamp,
            "reason": self.reason,
            "created_at": self.created_at,
        }


@dataclass
class DeviceOnlineUpdate:
    """设备在线状态更新"""
    device_id: str
    timestamp: datetime

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "device_id": self.device_id,
            "last_online": self.timestamp.isoformat().replace('+00:00', 'Z'),
            "status": "online",
        }


@dataclass
class DeviceOfflineUpdate:
    """设备离线状态更新"""
    device_id: str
    timestamp: datetime

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "device_id": self.device_id,
            "last_offline": self.timestamp.isoformat().replace('+00:00', 'Z'),
            "status": "offline",
        }
