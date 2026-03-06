"""
配置管理模块 - 使用 pydantic-settings 实现配置验证
所有敏感信息通过环境变量加载
"""

from functools import lru_cache
from typing import Dict
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

    # ==================== MQTT 配置 ====================
    mqtt_broker_host: str = Field(
        default="k5f33d11.ala.cn-hangzhou.emqxsl.cn",
        description="MQTT Broker 主机地址"
    )
    mqtt_broker_port: int = Field(default=8883, description="MQTT Broker 端口")
    mqtt_username: str = Field(default="mike", description="MQTT 用户名")
    mqtt_password: str = Field(default="", description="MQTT 密码")
    mqtt_client_id: str = Field(default="bms_ingestor", description="MQTT 客户端 ID")
    mqtt_tls_enable: bool = Field(default=True, description="是否启用 TLS")

    # ==================== Supabase 配置 ====================
    supabase_url: str = Field(
        default="https://eblrsbxjuttmdslqtqof.supabase.co",
        description="Supabase 项目 URL"
    )
    supabase_key: str = Field(
        default="",
        description="Supabase API 密钥"
    )

    @property
    def supabase_rest_url(self) -> str:
        """Supabase REST API URL"""
        return f"{self.supabase_url}/rest/v1"

    # ==================== 批处理与队列配置 ====================
    batch_size: int = Field(default=50, ge=1, le=1000, description="批处理大小")
    batch_timeout: int = Field(default=6, ge=1, le=60, description="批处理超时（秒）")
    queue_maxsize: int = Field(default=10000, ge=100, description="队列最大长度")

    # ==================== 日志配置 ====================
    log_level: str = Field(default="INFO", description="日志级别")
    log_format: str = Field(default="plain", description="日志格式 (plain/json)")

    # ==================== 告警映射配置 ====================
    # 在 settings 中定义默认告警映射
    alert_signal_map: Dict = Field(
        default_factory=lambda: {
            "01003001": {
                "type": "bms_warning",
                "severity": 2,
                "bit_map": {
                    "0": "cell_voltage_low_warning",
                    "1": "cell_voltage_high_warning",
                    "2": "cell_low_temperature_warning",
                    "3": "cell_high_temperature_warning",
                    "4": "total_voltage_high_warning",
                    "5": "total_voltage_low_warning",
                    "6": "cell_voltage_diff_warning",
                    "7": "mos_high_temperature_warning",
                    "8": "ambient_low_temperature_warning",
                    "9": "ambient_high_temperature_warning",
                }
            },
            "01002001": {
                "type": "bms_fault",
                "severity": 1,
                "bit_map": {
                    "0": "short_circuit",
                    "1": "undervoltage",
                    "2": "overvoltage",
                    "3": "discharge_overcurrent",
                    "4": "charge_overcurrent",
                    "5": "low_temperature",
                    "6": "over_temperature",
                    "7": "status_abnormal",
                    "8": "mos_abnormal",
                    "9": "total_voltage_overvoltage",
                    "10": "total_voltage_undervoltage",
                    "11": "cell_voltage_diff",
                }
            }
        },
        description="告警信号映射表"
    )

    # ==================== 遥测数组字段前缀映射 ====================
    telemetry_array_prefix_map: Dict = Field(
        default_factory=lambda: {
            "011170": "cell_voltages",      # 单位 mV
            "011290": "cell_socs",           # 单位 0.1%
            "011190": "cell_temperatures"    # 单位 0.1℃
        },
        description="遥测数组字段前缀映射"
    )

    # ==================== 监控 HTTP 服务配置 ====================
    enable_metrics: bool = Field(default=True, description="是否启用监控服务")
    metrics_host: str = Field(default="0.0.0.0", description="监控服务监听地址")
    metrics_port: int = Field(default=8000, ge=1, le=65535, description="监控服务端口")

    # ==================== 心跳配置 ====================
    heartbeat_interval: int = Field(default=60, ge=1, description="心跳间隔（秒）")

    # ==================== 文件日志配置 ====================
    log_to_file: bool = Field(default=False, description="是否启用文件日志")
    log_dir: str = Field(default="logs", description="日志文件目录")


@lru_cache()
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()


# 全局配置实例
settings = get_settings()
