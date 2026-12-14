"""Configuration loader and validator for the Supermarket Basket system."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ConfigLoader:
    """Loads and validates application configuration from a JSON file."""

    DEFAULT_CONFIG: dict[str, Any] = {
        "database_path": "supermarket_basket.db",
        "page_size": 20,
        "default_top_k": 10,
        "date_format": "%d/%m/%Y",
        "log_file": "logs/activity.log",
    }

    def __init__(self, config_path: str | Path = "config.json") -> None:
        self.config_path = Path(config_path)

    def load(self) -> dict[str, Any]:
        """Load configuration from disk and merge with defaults after validation."""
        config = dict(self.DEFAULT_CONFIG)
        if not self.config_path.exists():
            return config

        with self.config_path.open("r", encoding="utf-8") as file:
            raw_data = json.load(file)

        if not isinstance(raw_data, dict):
            raise ValueError("Configuration root must be a JSON object.")

        config.update(raw_data)
        self._validate(config)
        return config

    def _validate(self, config: dict[str, Any]) -> None:
        """Validate required configuration values and types."""
        if not isinstance(config.get("database_path"), str) or not config["database_path"].strip():
            raise ValueError("Invalid 'database_path' in configuration.")

        page_size = config.get("page_size")
        if not isinstance(page_size, int) or page_size <= 0:
            raise ValueError("'page_size' must be a positive integer.")

        default_top_k = config.get("default_top_k")
        if not isinstance(default_top_k, int) or default_top_k <= 0:
            raise ValueError("'default_top_k' must be a positive integer.")

        date_format = config.get("date_format")
        if not isinstance(date_format, str) or not date_format.strip():
            raise ValueError("Invalid 'date_format' in configuration.")

        log_file = config.get("log_file")
        if not isinstance(log_file, str) or not log_file.strip():
            raise ValueError("Invalid 'log_file' in configuration.")