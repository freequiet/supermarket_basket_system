"""Activity and error logging service writing to the configured log file."""

from __future__ import annotations

import logging
from pathlib import Path


class ActivityLogger:
    """Writes user operations and system errors to a dedicated log file."""

    def __init__(self, log_file: str | Path = "logs/activity.log") -> None:
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

        logger_name = f"supermarket_basket_logger_{self.log_file.resolve()}"
        self._logger = logging.getLogger(logger_name)
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False

        # Avoid attaching duplicate file handlers for the same log file
        has_target_handler = any(
            isinstance(h, logging.FileHandler)
            and Path(h.baseFilename).resolve() == self.log_file.resolve()
            for h in self._logger.handlers
        )
        if not has_target_handler:
            formatter = logging.Formatter(
                fmt="%(asctime)s %(levelname)s %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
            file_handler = logging.FileHandler(self.log_file, encoding="utf-8")
            file_handler.setFormatter(formatter)
            self._logger.addHandler(file_handler)

    def info(self, message: str) -> None:
        """Log an informational activity message and flush immediately."""
        self._logger.info(message)
        for handler in self._logger.handlers:
            handler.flush()

    def warning(self, message: str) -> None:
        """Log a warning message and flush immediately."""
        self._logger.warning(message)
        for handler in self._logger.handlers:
            handler.flush()

    def error(self, message: str) -> None:
        """Log an error message and flush immediately."""
        self._logger.error(message)
        for handler in self._logger.handlers:
            handler.flush()

    def log_import_success(self, file_name: str, imported_records: int) -> None:
        """Log a successful dataset import operation."""
        self.info(f"Dataset imported: {file_name}, {imported_records} records")

    def log_import_failure(self, file_name: str, reason: str) -> None:
        """Log a failed dataset import attempt."""
        self.error(f"Dataset import failed for '{file_name}': {reason}")

    def log_record_created(self, record_id: int, basket_id: int) -> None:
        """Log creation of a purchase record."""
        self.info(f"Purchase record created: record_id={record_id}, basket_id={basket_id}")

    def log_record_updated(self, record_id: int, old_item: str, new_item: str) -> None:
        """Log update of a purchase record item description."""
        self.info(
            f"Purchase record updated: record_id={record_id}, '{old_item}' -> '{new_item}'"
        )

    def log_record_deleted(self, record_id: int, basket_id: int, basket_deleted: bool) -> None:
        """Log deletion of a purchase record and whether its basket became empty."""
        self.info(
            f"Purchase record deleted: record_id={record_id}, basket_id={basket_id}, "
            f"empty_basket_deleted={basket_deleted}"
        )

    def log_basket_deleted(self, basket_id: int, records_deleted: int) -> None:
        """Log deletion of an entire basket and its records."""
        self.info(
            f"Basket deleted: basket_id={basket_id}, records_deleted={records_deleted}"
        )