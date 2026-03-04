import json
import shutil
import logging
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

SAMPLE_DIR = Path(__file__).parent.parent / "config-sample"
DEFAULT_CONFIG_DIR = Path(__file__).parent.parent / "config"

_config_cache: dict[str, Any] = {}
_active_config_dir: Optional[str] = None


def init_config(config_dir: Optional[str] = None) -> Path:
    """Initialize config directory; copy samples if empty. Stores path for later use."""
    global _active_config_dir
    target = Path(config_dir) if config_dir else DEFAULT_CONFIG_DIR
    target.mkdir(parents=True, exist_ok=True)
    _active_config_dir = str(target)

    for sample_file in SAMPLE_DIR.glob("*.json"):
        dest = target / sample_file.name
        if not dest.exists():
            shutil.copy2(sample_file, dest)
            logger.info("Copied sample config: %s -> %s", sample_file.name, dest)

    _config_cache.clear()
    return target


def _resolve_config_dir(config_dir: Optional[str] = None) -> Path:
    if config_dir:
        return Path(config_dir)
    if _active_config_dir:
        return Path(_active_config_dir)
    if DEFAULT_CONFIG_DIR.exists():
        return DEFAULT_CONFIG_DIR
    return SAMPLE_DIR


def load_config(name: str, config_dir: Optional[str] = None) -> dict:
    if name in _config_cache:
        return _config_cache[name]

    base = _resolve_config_dir(config_dir)
    path = base / f"{name}.json"
    if not path.exists():
        logger.warning("Config file not found: %s", path)
        return {}

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    _config_cache[name] = data
    return data


def save_config(name: str, data: dict, config_dir: Optional[str] = None):
    base = _resolve_config_dir(config_dir)
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{name}.json"

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    _config_cache[name] = data
    logger.info("Saved config: %s", path)


def reload_config(name: str, config_dir: Optional[str] = None) -> dict:
    _config_cache.pop(name, None)
    return load_config(name, config_dir)


def get_users(config_dir: Optional[str] = None) -> dict:
    return load_config("users", config_dir)


def get_groups(config_dir: Optional[str] = None) -> dict:
    return load_config("groups", config_dir)


def get_models_config(config_dir: Optional[str] = None) -> dict:
    return load_config("models", config_dir)


def get_prompts(config_dir: Optional[str] = None) -> dict:
    return load_config("prompts", config_dir)


def get_admin(config_dir: Optional[str] = None) -> dict:
    return load_config("admin", config_dir)
