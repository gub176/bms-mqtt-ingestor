# BMS MQTT Ingestor - Railway 部署指南

## Railway 简介

Railway 是一个现代化的云平台，支持长运行进程，非常适合部署 MQTT 服务这类需要持续连接的应用。

**优势：**
- ✅ 支持长运行进程（无执行时限）
- ✅ 自动从 GitHub 部署
- ✅ 免费额度：$5/月（足够个人使用）
- ✅ 自动 HTTPS
- ✅ 内置监控面板
- ✅ 环境变量管理

---

## 部署前准备

### 1. 注册 Railway 账号

访问 [railway.app](https://railway.app) 注册账号：
- 支持 GitHub 登录（推荐）
- 支持 Google 登录

### 2. 准备项目代码

确保项目已推送到 GitHub：

```bash
# 初始化 git（如果还没有）
git init

# 添加文件
git add .

# 提交
git commit -m "Initial commit"

# 推送到 GitHub
git remote add origin https://github.com/your-username/bms-mqtt-ingestor.git
git push -u origin main
```

---

## 部署方式一：通过 Dashboard 部署（推荐）

### 步骤 1：创建新项目

1. 登录 Railway Dashboard
2. 点击 **"New Project"**
3. 选择 **"Deploy from GitHub repo"**

### 步骤 2：连接 GitHub 仓库

1. 在授权列表中找到你的仓库 `bms-mqtt-ingestor`
2. 点击连接

### 步骤 3：配置环境变量

在 Railway Dashboard 中点击 **Variables**，添加以下变量：

```bash
# MQTT 配置
MQTT_BROKER_HOST=k5f33d11.ala.cn-hangzhou.emqxsl.cn
MQTT_BROKER_PORT=8883
MQTT_USERNAME=mike
MQTT_PASSWORD=Password123
MQTT_CLIENT_ID=bms_ingestor
MQTT_TLS_ENABLE=true

# Supabase 配置
SUPABASE_URL=https://eblrsbxjuttmdslqtqof.supabase.co
SUPABASE_KEY=sb_secret_xxx

# 批处理配置
BATCH_SIZE=50
BATCH_TIMEOUT=6
QUEUE_MAXSIZE=10000

# 日志配置
LOG_LEVEL=INFO
LOG_FORMAT=json
LOG_TO_FILE=false

# 监控配置
ENABLE_METRICS=true
METRICS_HOST=0.0.0.0
METRICS_PORT=8000

# 心跳配置
HEARTBEAT_INTERVAL=60
```

### 步骤 4：配置网络

1. 点击 **Networking**
2. 点击 **"Generate Domain"** 创建公网域名
3. 确认端口 `8000` 已开放

### 步骤 5：部署

Railway 会自动检测 `railway.toml` 并开始部署：
- 构建阶段：安装 Python 依赖
- 部署阶段：运行 `python main.py`

等待状态变为 **Running** 即部署成功。

---

## 部署方式二：通过 CLI 部署

### 步骤 1：安装 Railway CLI

```bash
npm install -g @railway/cli
```

### 步骤 2：登录

```bash
railway login
```

浏览器会自动打开登录页面。

### 步骤 3：初始化项目

```bash
cd bms-mqtt-ingestor
railway init
```

选择或创建项目。

### 步骤 4：配置环境变量

```bash
# 逐个添加环境变量
railway variables set MQTT_BROKER_HOST=k5f33d11.ala.cn-hangzhou.emqxsl.cn
railway variables set MQTT_BROKER_PORT=8883
railway variables set MQTT_USERNAME=mike
railway variables set MQTT_PASSWORD=Password123
railway variables set SUPABASE_KEY=sb_secret_xxx
railway variables set LOG_FORMAT=json
```

### 步骤 5：部署

```bash
# 推送到 Railway
railway up

# 查看部署日志
railway logs
```

---

## 部署方式三：使用 Docker 部署

Railway 也支持直接部署 Docker 镜像。

### 步骤 1：配置 Railway 使用 Docker

在项目设置中，添加 `Dockerfile` 路径（项目根目录已有）。

### 步骤 2：推送部署

Railway 会自动构建 Docker 镜像并部署。

---

## 验证部署

### 1. 检查服务状态

在 Railway Dashboard 查看：
- **Status**: Running
- **Deployments**: 最新的部署应为绿色

### 2. 访问监控面板

```bash
# 获取 Railway 分配的域名
# 例如：https://bms-ingestor-production.up.railway.app

# 访问监控面板
https://your-domain.railway.app/metrics

# 健康检查
https://your-domain.railway.app/health
```

### 3. 查看日志

**Dashboard 方式：**
- 点击项目 → **Logs** 查看实时日志

**CLI 方式：**
```bash
railway logs --follow
```

---

## 环境变量管理

### 按环境配置

Railway 支持多环境（Development / Production）：

```bash
# 切换到生产环境
railway environment production

# 设置生产环境变量
railway variables set ENV=production
```

### 使用 Railway 变量引用

可以在 `railway.toml` 中使用变量引用：

```toml
[deploy]
startCommand = "python main.py"

[variables]
ENV = "production"
PORT = "8000"
```

---

## 监控与告警

### Railway 内置监控

Dashboard 提供：
- CPU 使用率
- 内存使用率
- 网络流量
- 重启次数

### 应用监控

访问 `https://your-domain.railway.app/metrics` 查看详细指标。

### 设置告警

1. 点击项目 → **Settings**
2. 配置 **Restart Notifications**
3. 添加 Discord/Email 通知

---

## 费用说明

### 免费额度

- **$5/月** 免费额度
- 按使用量计费
- 未用完的额度不结转

### 计费项目

| 资源 | 价格 | 估算成本 |
|------|------|----------|
| 计算时间 | $0.000038/秒 | ~$1/月 |
| 内存 | $0.00000576/MB/秒 | ~$0.5/月 |
| 网络流出 | $0.10/GB | ~$0.1/月 |

**总计：约 $1.5-2/月**（个人使用）

### 升级付费

如果超出免费额度：
1. 进入 Dashboard → **Usage**
2. 绑定信用卡
3. 自动升级到付费计划

---

## 常见问题

### Q1: 服务频繁重启

**原因：** MQTT 连接超时或内存不足

**解决：**
```bash
# 增加内存限制（在 railway.toml）
[deploy]
memoryLimit = "512MB"
```

### Q2: 无法连接 MQTT

**检查：**
1. MQTT Broker 地址是否正确
2. 端口 8883 是否开放（TLS）
3. 用户名密码是否正确

**日志排查：**
```bash
railway logs | grep "MQTT"
```

### Q3: 环境变量未生效

**解决：**
```bash
# 重新部署触发变量加载
railway up --force

# 检查变量是否设置
railway variables list
```

### Q4: 如何回滚到之前的版本

```bash
# 查看历史部署
railway deployments list

# 回滚到指定版本
railway deployments rollback <deployment-id>
```

---

## 优化建议

### 1. 启用持久化存储（可选）

如果需持久化日志：

```bash
# 添加持久化卷
railway volumes add --mount /app/logs
```

### 2. 配置自动部署

1. 在 Railway Dashboard 连接 GitHub
2. 启用 **Auto-deploy**
3. 每次 push 到 main 分支自动部署

### 3. 使用自定义域名

```bash
# 添加自定义域名
railway domains add your-domain.com

# 配置 DNS CNAME 记录
railway domains list
```

---

## 完整部署检查清单

- [ ] 代码已推送到 GitHub
- [ ] Railway 账号已注册
- [ ] 项目已创建并连接 GitHub
- [ ] 所有环境变量已配置
- [ ] 端口 8000 已开放
- [ ] 域名已生成或配置
- [ ] 部署状态为 Running
- [ ] 监控面板可访问
- [ ] 日志正常输出

---

## 相关资源

- [Railway 官方文档](https://docs.railway.app)
- [Railway CLI 文档](https://docs.railway.app/cli)
- [Python 部署指南](https://docs.railway.app/deploy/python)
- [Railway 定价](https://railway.app/pricing)
