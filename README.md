# AIBark

AI 驱动的 Bark 消息推送中间层服务 + 跨平台桌面客户端。

## 项目简介

[Bark](https://bark.day.app) 是一个支持个人部署服务端、以设备为基本推送目标的 iOS/macOS 推送程序。

AIBark 在 Bark 之上构建了一个**完全兼容**的中间层 API，核心特性：

- **以用户为目标的广播推送**：一次请求，同时推送到同一用户下的所有设备
- **AI 智能处理**：自动分组路由、内容摘要、参数调整（铃声、优先级等）
- **用户组支持**：向一个组密钥发消息，广播到组内所有用户的所有设备
- **消息持久化**：推送内容保存在服务端，点击通知可查看完整原文
- **Windows/Linux 客户端**：系统托盘驻留，增量同步消息，弥补 Bark 仅支持 iOS/macOS 的不足

## 架构概览

```
外部调用方 (curl/MCP/App)
        │
        ▼
┌─────────────────────────┐
│   AIBark Server (API)   │  ← 完全兼容 Bark URL 格式
│   ┌───────────────────┐ │
│   │  Key 解析器       │ │  ← 区分设备key/用户key/组key
│   │  AI 路由器        │ │  ← 自动选择消息分组
│   │  AI 消息处理器    │ │  ← 生成标题/内容/调整参数
│   │  消息存储 (SQLite)│ │  ← 持久化 + 查阅URL
│   │  增量同步 API     │ │  ← 供客户端拉取
│   └───────────────────┘ │
│           │             │
│     Bark 批量转发       │
└─────────┬───────────────┘
          │
    ┌─────┴─────┐
    ▼           ▼
 iOS/macOS   Windows/Linux
 (Bark App)  (AIBark Client)
```

## Key 类型设计

AIBark 区分三类 key，使用前缀防止与原版 Bark device key 冲突：

| Key 类型 | 前缀 | 示例 | 说明 |
|---------|------|------|------|
| 原版设备 key | 无 | `aBcDeFgH...` | 直接透传到 Bark 服务端 |
| 用户 key | `AU_` | `AU_abc123` | 展开为该用户所有 device key，AI 处理后广播 |
| 用户组 key | `AG_` | `AG_team01` | 展开为组内所有用户的 device key，AI 处理后广播 |

对于不在 AIBark 注册表中的 key，直接作为原版设备 key 转发。

## Bark API 兼容性

AIBark 完全兼容标准 Bark 的 URL 格式和请求方式：

```bash
# URL 路径格式
/:key/:body
/:key/:title/:body
/:key/:title/:subtitle/:body

# GET 请求
curl https://your-aibark-server/AU_abc123/推送内容?group=分组

# POST 请求
curl -X POST https://your-aibark-server/AU_abc123 \
     -d 'body=推送内容&group=分组'

# POST JSON
curl -X "POST" "https://your-aibark-server/AU_abc123" \
     -H 'Content-Type: application/json; charset=utf-8' \
     -d '{"body": "Test Body", "title": "Test Title"}'

# /push 端点（key 放在 body 中）
curl -X "POST" "https://your-aibark-server/push" \
     -H 'Content-Type: application/json; charset=utf-8' \
     -d '{"body": "Test", "device_key": "AU_abc123"}'
```

### AIBark 扩展参数

在标准 Bark 参数基础上，AIBark 增加以下参数：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `ai` | 设为 `0` 跳过 AI 处理，直接透传 | `1`（启用） |
| `ai_history` | 设为 `1` 将历史消息作为上下文 | `0` |
| `ai_tools` | 设为 `1` 允许 AI 调用工具 | `0` |

### MCP 支持

兼容 Bark MCP 协议：

```json
{
  "servers": {
    "aibark": {
      "type": "http",
      "url": "https://your-aibark-server/mcp/{key}"
    }
  }
}
```

## AI 消息处理流程

1. **接收请求** → 解析 key 类型
2. **原版 key** → 直接代理转发到 Bark，结束
3. **用户/组 key** → 展开为所有目标 device key
4. **AI 路由**：若未指定 `group`，调用 Router 模型根据提示词配置自动选择分组
5. **AI 消息处理**：使用选定分组的提示词生成推送标题与内容，决定 `level`/`sound`/`badge` 等参数
6. **保存消息**到 SQLite，生成服务端查阅 URL（`/message/{id}`）
7. 将 `url` 参数设为查阅链接，调用 Bark `device_keys` 批量接口推送

## 项目结构

```
aibark-server/                   # 后端服务
├── main.py                      # FastAPI 应用入口
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── routers/
│   ├── bark.py                  # 兼容 Bark 推送端点
│   ├── mcp.py                   # MCP endpoint
│   ├── message.py               # 消息查阅页面
│   ├── sync.py                  # 客户端增量同步 API
│   └── admin.py                 # 管理后台 API
├── core/
│   ├── key_resolver.py          # Key 类型判断与展开
│   ├── ai_router.py             # AI 分组路由
│   ├── ai_handler.py            # AI 消息内容处理
│   └── bark_client.py           # 向 Bark 服务端转发
├── models/
│   └── db.py                    # SQLite ORM（消息历史）
├── config-sample/               # 配置样例（随程序分发）
│   ├── users.json
│   ├── groups.json
│   ├── models.json
│   ├── prompts.json
│   └── admin.json
└── utils/
    ├── first_run.py             # 首次启动生成 admin key
    └── oauth2.py                # OAuth2 外部登录

aibark-client/                   # 桌面客户端（Windows/Linux）
├── main.py                      # 程序入口
├── requirements.txt
├── aibark-client.spec            # PyInstaller 打包配置
├── ui/
│   ├── tray.py                  # 系统托盘图标
│   └── main_window.py           # 主窗口（group 标签页 + 消息列表）
├── core/
│   ├── sync.py                  # 增量同步逻辑
│   ├── cache.py                 # 本地 SQLite 缓存
│   └── cli.py                   # CLI 命令行接口
└── config/
    └── client.json              # 客户端配置
```

## Docker 部署

服务端设计为 Docker 友好，数据目录与配置目录分离：

```yaml
volumes:
  - ./config:/app/config       # 配置文件（持久化）
  - ./data:/app/data           # SQLite 数据库 + 日志（持久化）
```

程序目录（`/app/`）和样例目录（`/app/config-sample/`）不需要映射。首次启动时，若 `/app/config/` 为空，会自动从 `config-sample/` 复制默认配置并生成 admin key。

```bash
docker-compose up -d
```

## 管理后台

面向个人使用场景（管理员管理数个推送用户）：

- 首次启动自动生成 `admin_key`，写入 `config/admin.json` 和日志
- 支持配置 OAuth2 外部登录（可选），绑定后可用外部账户登录
- 管理界面：用户 CRUD、用户组管理、提示词配置、模型配置、消息历史查看

## 桌面客户端

弥补 Bark 仅支持 iOS/macOS 的不足，提供 Windows/Linux 消息查看能力。

### 核心特性

- **系统托盘驻留**：类似 QQ，常驻右下角，单击显示/隐藏主窗口
- **Group 标签页浏览**：以消息分组为标签页，按最新消息时间排序，支持手动置顶
- **增量同步**：以云端消息为主、推送为辅，本地仅做展示缓存
- **全量刷新**：手动触发全量同步
- **CLI 模式**：打包后的 exe 支持命令行查询消息（Linux 端同理）

### 打包分发

```bash
# Windows: PyInstaller 打包为单文件 exe
pyinstaller aibark-client.spec

# Linux: 同样使用 PyInstaller，或直接 python main.py（CLI 模式）
```

## 开发目录结构

```
AIBark/
├── main/                              # 主线分支（与远端同步）
└── vibe-YYMMDD-00X-TaskerName/       # Vibe Coding 工作分支
```
