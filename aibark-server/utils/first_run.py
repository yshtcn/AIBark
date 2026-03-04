import uuid
import logging
from pathlib import Path

from ..core.config_manager import init_config, load_config, save_config

logger = logging.getLogger(__name__)


def check_first_run(config_dir: str = None, data_dir: str = None):
    """
    Run on server startup:
    1. Initialize config directory (copy samples if needed)
    2. Generate admin_key if not set
    3. Ensure data directory exists
    """
    config_path = init_config(config_dir)
    logger.info("Config directory: %s", config_path)

    if data_dir:
        data_path = Path(data_dir)
        data_path.mkdir(parents=True, exist_ok=True)
        logger.info("Data directory: %s", data_path)

    admin = load_config("admin", config_dir)
    if not admin.get("admin_key"):
        admin_key = uuid.uuid4().hex
        admin["admin_key"] = admin_key
        save_config("admin", admin, config_dir)

        logger.info("=" * 60)
        logger.info("FIRST RUN: Admin key generated")
        logger.info("Admin Key: %s", admin_key)
        logger.info("Save this key! You need it to access the admin panel.")
        logger.info("It has been written to: %s/admin.json", config_path)
        logger.info("=" * 60)
    else:
        logger.info("Admin key already configured")
