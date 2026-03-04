import os
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from models.db import MessageDB
from utils.first_run import check_first_run
from routers import bark, message, sync, mcp, admin

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

CONFIG_DIR = os.environ.get("AIBARK_CONFIG_DIR", None)
DATA_DIR = os.environ.get("AIBARK_DATA_DIR", None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_first_run(config_dir=CONFIG_DIR, data_dir=DATA_DIR)

    db = MessageDB(data_dir=DATA_DIR)

    bark.init_db(db)
    message.init_db(db)
    sync.init_db(db)
    admin.init_db(db)

    logger.info("AIBark server started")
    yield
    logger.info("AIBark server shutting down")


app = FastAPI(
    title="AIBark",
    description="AI-powered Bark push notification middleware",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(message.router)
app.include_router(sync.router)
app.include_router(mcp.router)
app.include_router(admin.router)
app.include_router(bark.router)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
