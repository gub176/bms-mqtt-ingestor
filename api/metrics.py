"""
HTTP 监控服务模块
提供 /health 和 /metrics 端点
"""

import asyncio
import logging
from aiohttp import web

from config.settings import settings

logger = logging.getLogger("bms_ingestor.metrics")


# HTML 监控页面模板
METRICS_HTML = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>BMS MQTT Ingestor - 监控面板</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #1a1a2e;
            color: #eee;
            padding: 20px;
        }
        h1 { text-align: center; margin-bottom: 30px; color: #00d9ff; }
        .container { max-width: 1200px; margin: 0 auto; }
        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        .metric-card {
            background: #16213e;
            border-radius: 10px;
            padding: 20px;
            border-left: 4px solid #00d9ff;
        }
        .metric-card h3 {
            color: #888;
            font-size: 14px;
            margin-bottom: 10px;
        }
        .metric-value {
            font-size: 32px;
            font-weight: bold;
            color: #00d9ff;
        }
        .metric-unit { font-size: 14px; color: #666; margin-left: 5px; }
        .section {
            background: #16213e;
            border-radius: 10px;
            padding: 20px;
            margin-bottom: 20px;
        }
        .section h2 {
            color: #00d9ff;
            margin-bottom: 15px;
            font-size: 18px;
        }
        table { width: 100%; border-collapse: collapse; }
        th, td {
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #2a2a4a;
        }
        th { color: #888; font-weight: normal; }
        td { font-family: monospace; }
        .status-ok { color: #0f8; }
        .status-warn { color: #fa2; }
        .status-error { color: #f44; }
        .last-update {
            text-align: center;
            color: #666;
            font-size: 12px;
        }
        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }
        .updating { animation: pulse 1s infinite; }
    </style>
</head>
<body>
    <div class="container">
        <h1>BMS MQTT Ingestor - 监控面板</h1>
        <div id="metrics"></div>
        <p class="last-update">上次更新：<span id="update-time">-</span></p>
    </div>
    <script>
        async function fetchMetrics() {
            try {
                const res = await fetch('/metrics/data');
                const data = await res.json();
                renderMetrics(data);
                document.getElementById('update-time').textContent = new Date().toLocaleTimeString();
            } catch (e) {
                console.error('Failed to fetch metrics:', e);
            }
        }
        function renderMetrics(data) {
            const messages = data.messages_received_total || 0;
            const processed = data.messages_processed_total || 0;
            const dropped = data.messages_dropped_total || 0;
            const errors = data.supabase_errors || 0;
            const dropRate = messages > 0 ? ((dropped / messages) * 100).toFixed(2) : 0;
            const errorRate = messages > 0 ? ((errors / messages) * 100).toFixed(2) : 0;
            let statusClass = 'status-ok';
            let statusText = '正常';
            if (parseFloat(dropRate) > 1 || parseFloat(errorRate) > 1) {
                statusClass = 'status-warn';
                statusText = '警告';
            }
            if (parseFloat(dropRate) > 5 || parseFloat(errorRate) > 5) {
                statusClass = 'status-error';
                statusText = '异常';
            }
            const html = `
                <div class="section">
                    <h2>系统状态 <span class="${statusClass}">● ${statusText}</span></h2>
                </div>
                <div class="metrics-grid">
                    <div class="metric-card">
                        <h3>接收消息</h3>
                        <span class="metric-value">${messages.toLocaleString()}</span>
                        <span class="metric-unit">条</span>
                    </div>
                    <div class="metric-card">
                        <h3>处理消息</h3>
                        <span class="metric-value">${processed.toLocaleString()}</span>
                        <span class="metric-unit">条</span>
                    </div>
                    <div class="metric-card">
                        <h3>丢弃消息</h3>
                        <span class="metric-value" style="color: ${dropped > 0 ? '#f44' : '#0f8'}">${dropped.toLocaleString()}</span>
                        <span class="metric-unit">条 (${dropRate}%)</span>
                    </div>
                    <div class="metric-card">
                        <h3>队列大小</h3>
                        <span class="metric-value">${(data.queue_size || 0).toLocaleString()}</span>
                        <span class="metric-unit">条</span>
                    </div>
                    <div class="metric-card">
                        <h3>Supabase 错误</h3>
                        <span class="metric-value" style="color: ${errors > 0 ? '#f44' : '#0f8'}">${errors.toLocaleString()}</span>
                        <span class="metric-unit">次 (${errorRate}%)</span>
                    </div>
                    <div class="metric-card">
                        <h3>批处理次数</h3>
                        <span class="metric-value">${(data.batch_flushes || 0).toLocaleString()}</span>
                        <span class="metric-unit">次</span>
                    </div>
                </div>
                <div class="metrics-grid">
                    <div class="metric-card" style="border-left-color: #0f8;">
                        <h3>遥测消息</h3>
                        <span class="metric-value" style="color: #0f8;">${(data.telemetry_received || 0).toLocaleString()}</span>
                    </div>
                    <div class="metric-card" style="border-left-color: #00d9ff;">
                        <h3>遥信消息</h3>
                        <span class="metric-value" style="color: #00d9ff;">${(data.status_received || 0).toLocaleString()}</span>
                    </div>
                    <div class="metric-card" style="border-left-color: #fa2;">
                        <h3>告警生成</h3>
                        <span class="metric-value" style="color: #fa2;">${(data.alerts_generated || 0).toLocaleString()}</span>
                    </div>
                    <div class="metric-card" style="border-left-color: #f0f;">
                        <h3>告警更新</h3>
                        <span class="metric-value" style="color: #f0f;">${(data.alerts_updated || 0).toLocaleString()}</span>
                    </div>
                </div>
                <div class="section">
                    <h2>批量统计</h2>
                    <table>
                        <tr><th>类型</th><th>数量</th></tr>
                        <tr><td>遥测批次</td><td>${(data.batch_telemetry || 0).toLocaleString()}</td></tr>
                        <tr><td>状态批次</td><td>${(data.batch_status || 0).toLocaleString()}</td></tr>
                        <tr><td>告警批次</td><td>${(data.batch_alerts || 0).toLocaleString()}</td></tr>
                        <tr><td>离线事件</td><td>${(data.batch_offline_events || 0).toLocaleString()}</td></tr>
                    </table>
                </div>
            `;
            document.getElementById('metrics').innerHTML = html;
        }
        // 初始加载和自动刷新
        fetchMetrics();
        setInterval(fetchMetrics, 3000);
    </script>
</body>
</html>
"""


class MetricsService:
    """
    HTTP 监控服务

    端点：
    - GET /health - 健康检查
    - GET /metrics - 指标数据
    """

    def __init__(self, metrics_collector, queue: asyncio.Queue = None):
        """
        初始化监控服务

        Args:
            metrics_collector: 指标收集器
            queue: 数据队列（用于获取队列大小）
        """
        self.metrics_collector = metrics_collector
        self.queue = queue
        self._app: web.Application = None
        self._runner: web.AppRunner = None

    async def _health_handler(self, request: web.Request) -> web.Response:
        """健康检查处理器"""
        return web.Response(text="OK")

    async def _metrics_handler(self, request: web.Request) -> web.Response:
        """指标数据处理器（HTML 页面）"""
        return web.Response(text=METRICS_HTML, content_type="text/html")

    async def _metrics_data_handler(self, request: web.Request) -> web.Response:
        """指标数据处理器（JSON 格式）"""
        stats = await self.metrics_collector.get_stats()

        # 更新队列大小
        if self.queue is not None:
            stats["queue_size"] = self.queue.qsize()

        return web.json_response(stats)

    async def _metrics_text_handler(self, request: web.Request) -> web.Response:
        """指标数据处理器（Prometheus 纯文本格式）"""
        stats = await self.metrics_collector.get_stats()

        # 更新队列大小
        if self.queue is not None:
            stats["queue_size"] = self.queue.qsize()

        # 格式化输出
        lines = [
            f"{k} {v}"
            for k, v in stats.items()
            if isinstance(v, (int, float))
        ]
        return web.Response(text="\n".join(lines), content_type="text/plain")

    async def start(self) -> None:
        """启动监控服务"""
        if not settings.enable_metrics:
            logger.info("Metrics service disabled")
            return

        self._app = web.Application()
        self._app.router.add_get("/health", self._health_handler)
        self._app.router.add_get("/metrics", self._metrics_handler)
        self._app.router.add_get("/metrics/data", self._metrics_data_handler)
        self._app.router.add_get("/metrics/text", self._metrics_text_handler)

        self._runner = web.AppRunner(self._app)
        await self._runner.setup()

        site = web.TCPSite(
            self._runner,
            settings.metrics_host,
            settings.metrics_port
        )
        await site.start()

        logger.info(
            f"Metrics server listening on {settings.metrics_host}:{settings.metrics_port}"
        )

    async def stop(self) -> None:
        """停止监控服务"""
        if self._runner:
            await self._runner.cleanup()
            logger.info("Metrics server stopped")

    async def run_forever(self) -> None:
        """
        运行监控服务（用于后台任务）

        持续运行直到被取消
        """
        if not settings.enable_metrics:
            while True:
                await asyncio.sleep(3600)
            return

        try:
            await self.start()
            # 保持运行
            while True:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            logger.info("Metrics service cancelled")
            await self.stop()
            raise
