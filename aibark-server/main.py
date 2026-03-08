import os
import json
import logging
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse

from models.db import MessageDB
from utils.first_run import check_first_run
from core.async_processor import AsyncProcessor
from core.notification_hub import NotificationHub
from routers import bark, message, sync, mcp, admin
from routers.admin_ui import router as admin_ui_router
from routers.setup import router as setup_router, check_setup_status, is_setup_completed
from routers.web_client import router as web_client_router, init_deps as web_client_init
from routers.landing import router as landing_router, init_config_dir as landing_init

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

def _load_version() -> str:
    for base in (Path(__file__).resolve().parent, Path(__file__).resolve().parent.parent):
        p = base / "version.json"
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                return data.get("version") or data.get("server") or "unknown"
            except Exception:
                pass
    return "unknown"

SERVER_VERSION = _load_version()
mcp.init_version(SERVER_VERSION)
logger.info("AIBark Server v%s starting", SERVER_VERSION)

CONFIG_DIR = os.environ.get("AIBARK_CONFIG_DIR", None)
DATA_DIR = os.environ.get("AIBARK_DATA_DIR", None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_first_run(config_dir=CONFIG_DIR, data_dir=DATA_DIR)
    check_setup_status()

    db = MessageDB(data_dir=DATA_DIR)
    hub = NotificationHub()
    processor = AsyncProcessor(db, config_dir=CONFIG_DIR, hub=hub)

    bark.init_db(db)
    bark.init_processor(processor)
    bark.init_hub(hub)
    mcp.init_db(db)
    mcp.init_processor(processor)
    mcp.init_hub(hub)
    message.init_db(db)
    sync.init_db(db)
    sync.init_hub(hub)
    admin.init_db(db)
    admin.init_processor(processor)
    web_client_init(db, hub, config_dir=CONFIG_DIR)
    landing_init(config_dir=CONFIG_DIR)

    if is_setup_completed():
        await processor.start()
        logger.info("AIBark server started (setup completed, async processor running)")
    else:
        logger.info("AIBark server started - SETUP REQUIRED")
        logger.info("Open http://localhost:%s/setup in your browser to complete setup",
                     os.environ.get("AIBARK_PORT", "8999"))

    yield

    await processor.stop()
    logger.info("AIBark server shutting down")


app = FastAPI(
    title="AIBark",
    description="AI-powered Bark push notification middleware",
    version=SERVER_VERSION,
    lifespan=lifespan,
)

SETUP_PASSTHROUGH = {"/setup", "/setup/status", "/setup/save", "/healthz", "/openapi.json", "/docs", "/redoc", "/admin/dashboard", "/mcp", "/app", "/validate-key"}


@app.middleware("http")
async def setup_guard(request: Request, call_next):
    if not is_setup_completed():
        path = request.url.path
        if not any(path.startswith(p) for p in SETUP_PASSTHROUGH):
            return RedirectResponse("/setup")
    return await call_next(request)


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "setup_completed": is_setup_completed()}

app.include_router(setup_router)
app.include_router(admin_ui_router)
app.include_router(web_client_router)
app.include_router(message.router)
app.include_router(sync.router)
app.include_router(mcp.router)
app.include_router(admin.router)
app.include_router(landing_router)
app.include_router(bark.router)
