# BMS MQTT Ingestor

BMS（电池管理系统）MQTT 数据摄取器，异步架构，将 MQTT 消息转发到 Supabase 数据库。

## 功能特性

- **异步架构**：基于 asyncio + aiomqtt + httpx 实现高并发
- **批处理优化**：批量写入 Supabase，减少数据库写入频率
- **告警去重**：基于位图的告警状态追踪，避免重复插入
- **离线检测**：通过 MQTT will 机制检测设备离线
- **动态数组解析**：支持单体电芯电压/SOC/温度数组字段
- **监控服务**：提供 /health 和 /metrics 端点

## 项目结构

```
bms_mqtt_ingestor/
├── main.py              # 入口文件
├── README.md            # 项目文档
├── requirements.txt     # 依赖列表
├── .env                 # 环境变量配置（需自行创建）
├── .env.example         # 环境变量模板
├── ingestor.py.bak      # 原单文件版本备份
├── config/
│   ├── __init__.py
│   └── settings.py      # 配置管理（支持环境变量）
├── core/
│   ├── __init__.py
│   ├── mqtt_client.py   # MQTT 客户端与消息处理
│   ├── batch_worker.py  # 批处理逻辑
│   └── alert_detector.py # 告警检测器
├── utils/
│   ├── __init__.py
│   └── logging.py       # 日志配置
├── api/
│   ├── __init__.py
│   └── metrics.py       # HTTP 监控服务
├── models/
│   ├── __init__.py
│   └── schemas.py       # 数据模型定义
└── __pycache__/         # Python 字节码缓存
```

## 安装

1. 安装依赖：

```bash
pip install -r requirements.txt
```

2. 配置环境变量：

```bash
cp .env.example .env
# 编辑 .env 文件，填入配置
```

### 环境变量说明

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `MQTT_BROKER_HOST` | MQTT Broker 地址 | - |
| `MQTT_BROKER_PORT` | MQTT Broker 端口 | 8883 |
| `MQTT_USERNAME` | MQTT 用户名 | - |
| `MQTT_PASSWORD` | MQTT 密码 | - |
| `SUPABASE_URL` | Supabase 项目 URL | - |
| `SUPABASE_KEY` | Supabase API 密钥 | - |
| `BATCH_SIZE` | 批处理大小 | 50 |
| `BATCH_TIMEOUT` | 批处理超时（秒） | 6 |
| `LOG_LEVEL` | 日志级别 | INFO |
| `LOG_FORMAT` | 日志格式 (plain/json) | plain |
| `LOG_TO_FILE` | 是否启用文件日志 | false |
| `LOG_DIR` | 日志文件目录 | logs |
| `ENABLE_METRICS` | 是否启用监控 | true |
| `METRICS_PORT` | 监控服务端口 | 8000 |

## 部署

### Railway 部署（推荐）

```bash
# 推送到 GitHub
git push

# 在 Railway Dashboard 连接 GitHub 仓库
# 配置环境变量
# 自动部署完成
```

详细部署文档请参阅 [DEPLOY_RAILWAY.md](DEPLOY_RAILWAY.md)

### 本地运行

```bash
python main.py
```

### 测试验证

启动后可访问以下端点：

- **健康检查**: `http://localhost:8000/health` - 返回 "OK"
- **监控面板**: `http://localhost:8000/metrics` - HTML 可视化页面（3 秒自动刷新）
- **指标数据**: `http://localhost:8000/metrics/data` - JSON 格式指标
- **Prometheus 格式**: `http://localhost:8000/metrics/text` - Prometheus 格式指标

示例输出：
```
messages_received_total 0
messages_processed_total 0
queue_size 0
supabase_errors 0
...
```

## 监控端点

- **健康检查**: `GET /health` - 返回 "OK"
- **指标数据**: `GET /metrics` - 返回 Prometheus 格式指标

### 指标说明

| 指标 | 说明 |
|------|------|
| `messages_received_total` | 接收消息总数 |
| `messages_processed_total` | 处理消息总数 |
| `messages_dropped_total` | 丢弃消息总数 |
| `telemetry_received` | 遥测消息数 |
| `status_received` | 遥信消息数 |
| `alerts_generated` | 生成告警数 |
| `alerts_updated` | 更新告警数 |
| `queue_size` | 当前队列大小 |
| `supabase_errors` | Supabase 错误数 |

## MQTT 协议

### 主题

- 订阅：`ess/bms/+/up`（设备上行）
- 订阅：`ess/bms/+/will`（设备离线事件）
- 发布：`ess/bms/{devId}/down`（设备下行响应）

### 消息类型

| msgType | 说明 | 处理 |
|---------|------|------|
| 100 | 登录请求 | 返回登录响应，更新设备在线状态 |
| 200 | 心跳请求 | 更新设备在线状态 |
| 300 | 遥测数据 | 解析并存储遥测数据 |
| 310 | 遥信数据 | 解析状态，检测告警 |

### 遥测数组字段

| 前缀 | 字段名 | 单位 |
|------|--------|------|
| 011170xx | cell_voltages | mV |
| 011290xx | cell_socs | 0.1% |
| 011190xx | cell_temperatures | 0.1℃ |

## 告警类型

### 告警信号 01003001（预警）

| 位 | 告警类型 |
|----|----------|
| 0 | cell_voltage_low_warning |
| 1 | cell_voltage_high_warning |
| 2 | cell_low_temperature_warning |
| 3 | cell_high_temperature_warning |
| 4 | total_voltage_high_warning |
| 5 | total_voltage_low_warning |
| 6 | cell_voltage_diff_warning |
| 7 | mos_high_temperature_warning |
| 8 | ambient_low_temperature_warning |
| 9 | ambient_high_temperature_warning |

### 告警信号 01002001（故障）

| 位 | 告警类型 |
|----|----------|
| 0 | short_circuit |
| 1 | undervoltage |
| 2 | overvoltage |
| 3 | discharge_overcurrent |
| 4 | charge_overcurrent |
| 5 | low_temperature |
| 6 | over_temperature |
| 7 | status_abnormal |
| 8 | mos_abnormal |
| 9 | total_voltage_overvoltage |
| 10 | total_voltage_undervoltage |
| 11 | cell_voltage_diff |

## 安全注意事项

1. **敏感配置**：请使用 `.env` 文件或环境变量配置敏感信息，不要硬编码
2. **TLS 加密**：生产环境请启用 MQTT TLS 加密
3. **密钥保护**：Supabase 密钥请妥善保管，定期轮换
"# bms-mqtt-ingestor" 
