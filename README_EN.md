# AIBark

[中文说明](README.md)

AI-powered middleware for [Bark](https://bark.day.app) push notifications + cross-platform desktop client.

## What is AIBark?

[Bark](https://bark.day.app) is a self-hosted iOS/macOS push notification service that uses device-level keys. AIBark builds a **fully compatible** intelligent middleware layer on top of Bark, solving three key problems:

1. **Raw push messages are messy** — Notifications from external systems (monitoring alerts, NAS reports, cron jobs) are often verbose and unformatted. AIBark uses AI to automatically rewrite them into clean title + summary format, and intelligently selects notification groups and priority levels.
2. **One user, many devices** — In vanilla Bark, one key equals one device. AIBark introduces user keys (`AU_`) and group keys (`AG_`) — one request broadcasts to all devices.
3. **No Bark on Windows/Linux** — AIBark provides a desktop client that syncs messages via API, bringing push notifications to non-Apple platforms.

## Features

### Server

- **Full Bark API compatibility** — Supports all Bark URL formats and parameters; drop-in replacement for your Bark server address
- **AI smart routing** — Automatically categorizes messages into groups (alerts / news / system / general), each with independent AI prompts and models
- **AI content rewriting** — Transforms raw messages into mobile-friendly title + summary; supports `{{original_body}}` variable to reference original content
- **Multi-model support** — Compatible with any OpenAI-format API (GPT / Claude / GLM / Ollama etc.), with model group fallback / random strategies
- **Custom API parameters** — The `choices` field in model config supports arbitrary parameters; dot notation auto-expands to nested objects
- **Message persistence** — All push content saved to SQLite; tapping a notification opens the full original message
- **Update & recall** — Update already-pushed notifications or recall them from the notification center
- **Admin dashboard** — Built-in web UI: user management, AI config, message history, processing queue
- **MCP protocol** — Compatible with Bark MCP for use as an AI Agent's push tool
- **Docker deployment** — Dockerfile and docker-compose included

### Desktop Client

- **System tray** — Sits in the taskbar; click to show/hide the main window
- **Group tab browsing** — Messages organized by group as tabs, sorted by latest message time
- **Incremental sync** — Cloud-first sync with local display cache
- **Desktop notifications** — New message popups; click to open the message
- **CLI mode** — Command-line message querying after packaging

## Architecture

```
External callers (curl / MCP / scripts / apps)
        │
        ▼
┌─────────────────────────────┐
│    AIBark Server (API)      │  ← Bark URL compatible
│    ┌──────────────────────┐ │
│    │  Key Resolver        │ │  ← Device key / User key / Group key
│    │  AI Router (Step 1)  │ │  ← Keywords → AI auto-grouping
│    │  AI Handler (Step 2) │ │  ← Rewrite title/body/params
│    │  Bark Push (Step 3)  │ │  ← Batch forward to Bark server
│    │  Storage (SQLite)    │ │  ← Persistence + view URL
│    │  Sync API            │ │  ← For desktop client
│    └──────────────────────┘ │
└─────────┬───────────────────┘
          │
    ┌─────┴─────┐
    ▼           ▼
 iOS/macOS   Windows/Linux
 (Bark App)  (AIBark Client)
```

## Quick Start

### Docker Deployment (Recommended)

```bash
# 1. Create working directory
mkdir aibark && cd aibark

# 2. Create docker-compose.yml
cat > docker-compose.yml << 'EOF'
services:
  aibark:
    image: your-registry/aibark:latest
    container_name: aibark-server
    ports:
      - "8000:8000"
    volumes:
      - ./config:/app/config
      - ./data:/app/data
    environment:
      - AIBARK_CONFIG_DIR=/app/config
      - AIBARK_DATA_DIR=/app/data
    restart: unless-stopped
EOF

# 3. Start
docker-compose up -d

# 4. Open browser for initial setup
#    http://your-server:8000/setup
```

On first launch, if `config/` is empty, default configs are automatically copied from built-in samples and an admin key is generated (logged to console and saved in `config/admin.json`).

### Local Development

```bash
cd aibark-server

# Install dependencies (Python 3.12+)
pip install -r requirements.txt

# Start (default port 8999, dev mode with auto-reload)
python -m uvicorn main:app --host 0.0.0.0 --port 8999 --reload

# Or use the PowerShell script (Windows)
.\run.ps1
.\run.ps1 -Port 9000 -NoReload
```

### Initial Setup Wizard

Visit `http://your-server/setup` to configure:

1. **Server public URL** — Used to generate message view links (e.g., `https://aibark.example.com`)
2. **Bark server address** — The actual Bark server for push delivery (e.g., `https://api.day.app`)
3. **Admin key** — Auto-generated, used to log into the admin dashboard

After setup, visit `/admin/dashboard` to access the admin panel.

## API Usage

### Basic Push

AIBark is fully compatible with standard Bark URL formats:

```bash
# URL path formats
GET  /:key/:body
GET  /:key/:title/:body
GET  /:key/:title/:subtitle/:body

# GET request
curl "https://aibark.example.com/AU_abc123/Hello%20World?group=general"

# POST JSON
curl -X POST "https://aibark.example.com/AU_abc123" \
     -H 'Content-Type: application/json' \
     -d '{"title": "Alert", "body": "Server CPU at 95%"}'

# /push endpoint
curl -X POST "https://aibark.example.com/push" \
     -H 'Content-Type: application/json' \
     -d '{"device_key": "AU_abc123", "title": "Alert", "body": "Server CPU at 95%"}'
```

### Key Types

| Key Type | Prefix | Example | Description |
|----------|--------|---------|-------------|
| Device key | None | `aBcDeFgH...` | Direct passthrough to Bark, no AI processing |
| User key | `AU_` | `AU_abc123` | AI processes then broadcasts to all user devices |
| Group key | `AG_` | `AG_team01` | AI processes then broadcasts to all users' devices in group |

### AIBark Extended Parameters

In addition to standard Bark parameters:

| Parameter | Description | Default |
|-----------|-------------|---------|
| `ai` | Set to `0` to skip AI processing, push raw content | `1` (enabled) |
| `ai_history` | Set to `1` to pass same-group message history as AI context | `0` |

### MCP Protocol

```json
{
  "servers": {
    "aibark": {
      "type": "http",
      "url": "https://aibark.example.com/mcp/{key}"
    }
  }
}
```

## AI Processing Pipeline

```
Receive push request
    │
    ├─ Device key → Direct proxy to Bark
    │
    └─ User/Group key → Expand to all target devices
         │
    Step 1: Routing
         │  Group specified → Use directly
         │  Group mapping → Map to system group
         │  Keyword match → Fast grouping (no AI call)
         │  None matched → Call Router AI to select group
         │
    Step 2: Processing
         │  Group set to "direct" → Pass through as-is
         │  Otherwise → Call Handler AI to rewrite title/body/params
         │  Supports {{original_body}} variables to reference original text
         │
    Step 3: Push
         │  Save to SQLite, generate view URL
         │  Set url parameter to view link
         │  Call Bark batch API to push to all devices
         ▼
    Done
```

## Configuration

All config files are in the `config/` directory, JSON format. Auto-copied from `config-sample/` on first launch.

### admin.json — System Settings

```json
{
  "admin_key": "auto-generated-admin-key",
  "setup_completed": true,
  "server_url": "https://aibark.example.com",
  "bark_server": "https://api.day.app"
}
```

### users.json — User Management

```json
{
  "user1": {
    "aibark_key": "AU_example_key",
    "bark_url": [
      "https://api.day.app/device_key_1",
      "https://api.day.app/device_key_2"
    ],
    "nickname": "User One",
    "default_Router": "",
    "default_MessageHandler": ""
  }
}
```

- `bark_url`: All Bark push URLs for this user's devices (can be on different Bark servers)
- `default_Router` / `default_MessageHandler`: Per-user model group overrides

### groups.json — User Groups

```json
{
  "family": {
    "aibark_key": "AG_family_group",
    "user_ids": ["user1", "user2"]
  }
}
```

### models.json — AI Model Configuration

```json
{
  "models": {
    "gpt4o-mini": {
      "model": "gpt-4o-mini",
      "API_type": "OpenAI",
      "url": "https://api.openai.com/v1/chat/completions",
      "API_key": "sk-your-api-key",
      "timeout": 30,
      "choices": {
        "response_format": "json_object"
      }
    },
    "glm-4.7-nothink": {
      "model": "glm-4.7",
      "API_type": "OpenAI",
      "url": "https://open.bigmodel.cn/api/coding/paas/v4/chat/completions",
      "API_key": "your-api-key",
      "timeout": 120,
      "choices": {
        "response_format": "json_object",
        "thinking.type": "disabled"
      }
    },
    "local-ollama": {
      "model": "qwen2.5:7b",
      "API_type": "OpenAI",
      "url": "http://localhost:11434/v1/chat/completions",
      "API_key": "ollama",
      "timeout": 120,
      "choices": {
        "response_format": "json_object",
        "options.temperature": 0.7
      }
    }
  },
  "model_Group": {
    "default_group": {
      "type": "random",
      "models": ["gpt4o-mini", "glm-4.7-nothink"]
    }
  },
  "default_Router": "default_group",
  "default_MessageHandler": "default_group"
}
```

**Model group strategies:**
- `random`: Randomly select a model; on failure, try the rest
- `fallback`: Try models in order; stop at first success

**`choices` custom parameters:**

All fields in `choices` are merged into the API request payload. Dot notation auto-expands to nested objects:

```json
{"thinking.type": "disabled"}      → sent as {"thinking": {"type": "disabled"}}
{"options.temperature": 0.7}       → sent as {"options": {"temperature": 0.7}}
{"response_format": "json_object"} → sent as {"response_format": {"type": "json_object"}}
```

This adapts to vendor-specific parameters (GLM thinking toggle, Ollama options, etc.).

### prompts.json — AI Groups & Prompts

```json
{
  "router": {
    "system_prompt": "Router system prompt...",
    "model_group": "default_group",
    "group_mapping": {
      "stock": "finance"
    }
  },
  "groups": {
    "alerts": {
      "description": "Alert and monitoring messages",
      "keywords": ["alert", "error", "down", "crash"],
      "handler_model_group": "default_group",
      "use_history": false,
      "handler_prompt": "You are an alert message processor...",
      "default_params": {
        "level": "timeSensitive",
        "sound": "glass"
      }
    }
  }
}
```

**Routing priority:** Specified group → Group mapping → Keyword match → AI routing

**Group config fields:**
- `description`: Group description (referenced by AI router)
- `keywords`: Keyword list for fast grouping without AI
- `handler_model_group`: Model group for this group (set to `direct` to skip AI and pass through)
- `use_history`: Whether to pass same-group history as AI context
- `handler_prompt`: AI handler prompt (describe role and rules; JSON output format is auto-appended by system)
- `default_params`: Default Bark push parameters (level / sound / badge etc.)

## Admin Dashboard

Visit `/admin/dashboard` and log in with your `admin_key`.

Features:
- **Overview** — System status, user count, message stats
- **User Management** — CRUD users, devices, per-user model overrides
- **User Groups** — Broadcast group management
- **AI Groups & Prompts** — Router config, group management, prompt editing
- **AI Models** — Model and model group management
- **Processing Queue** — View processing status; retry / skip / edit / delete
- **Message History** — Browse messages; resend / recall / batch delete
- **Compose** — Send test messages to users or groups
- **Settings** — Server URL and Bark server config

Message detail view shows the full AI relay pipeline (3-step timeline):
- Step 1 Routing: source, handler group, model, AI API request parameters
- Step 2 Processing: AI input/output, prompt, raw response
- Step 3 Push: Bark push URLs, device count, full payload

## Desktop Client

Fills the gap for non-Apple platforms.

### Install

```bash
cd aibark-client
pip install -r requirements.txt
python main.py
```

### Package

```bash
# Windows: PyInstaller single-file exe
pyinstaller aibark-client.spec

# Linux: Same with PyInstaller, or run directly with python main.py
```

### Configuration

Configure on first launch via the UI, or edit `data/client.json`:

```json
{
  "server_url": "https://aibark.example.com",
  "aibark_key": "AU_your_key"
}
```

## Project Structure

```
aibark-server/                   # Server
├── main.py                      # FastAPI entry point
├── Dockerfile / docker-compose.yml
├── requirements.txt
├── routers/
│   ├── bark.py                  # Bark-compatible push endpoints
│   ├── mcp.py                   # MCP protocol endpoint
│   ├── message.py               # Message view page
│   ├── sync.py                  # Client incremental sync API
│   ├── admin.py                 # Admin API
│   └── admin_ui.py              # Admin dashboard frontend
├── core/
│   ├── key_resolver.py          # Key type resolution
│   ├── ai_router.py             # AI group routing (Step 1)
│   ├── ai_handler.py            # AI message processing (Step 2)
│   ├── ai_client.py             # AI model calls (fallback/random)
│   ├── bark_client.py           # Bark push forwarding (Step 3)
│   ├── async_processor.py       # Background async processing queue
│   └── config_manager.py        # Config file management
├── models/
│   └── db.py                    # SQLite data model
├── config-sample/               # Sample configs
└── utils/
    ├── first_run.py             # First-run initialization
    └── oauth2.py                # OAuth2 login (optional)

aibark-client/                   # Desktop client
├── main.py                      # Entry point
├── requirements.txt
├── aibark-client.spec           # PyInstaller config
├── ui/
│   ├── tray.py                  # System tray icon
│   └── main_window.py           # Main window
├── core/
│   ├── sync.py                  # Incremental sync
│   ├── cache.py                 # Local SQLite cache
│   └── cli.py                   # CLI interface
└── config/
    └── client.json              # Client config
```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `AIBARK_CONFIG_DIR` | Config file directory | `./config` |
| `AIBARK_DATA_DIR` | Data directory (SQLite + logs) | `./data` |
| `AIBARK_PORT` | Server port (log hint only) | `8999` |

## License

MIT
