"""Application entry point for Supermarket Basket Data Management and AI-Ready Analytics System."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

import streamlit as st

# Ensure project root is on sys.path regardless of working directory
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from analytics.algorithm_service import AlgorithmService
from analytics.basket_analytics import BasketAnalytics
from data.config_loader import ConfigLoader
from data.data_cleaner import DataCleaner
from data.data_loader import DataLoader
from database.basket_repository import BasketRepository
from database.database_manager import DatabaseManager
from services.activity_logger import ActivityLogger
from services.report_exporter import ReportExporter
from services.visualisation_service import VisualisationService
from ui.user_interface import UserInterface


@st.cache_resource
def init_services(config_path_str: str) -> dict[str, Any]:
    """Initialize and cache singleton service instances for the application lifecycle."""
    config_loader = ConfigLoader(config_path_str)
    config = config_loader.load()

    db_path = Path(config["database_path"])
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path

    log_path = Path(config["log_file"])
    if not log_path.is_absolute():
        log_path = PROJECT_ROOT / log_path

    logger = ActivityLogger(log_file=log_path)
    db_manager = DatabaseManager(db_path=db_path)
    db_manager.create_tables()

    loader = DataLoader()
    cleaner = DataCleaner(date_format=str(config["date_format"]))
    repository = BasketRepository(db_manager=db_manager)
    analytics = BasketAnalytics(db_manager=db_manager)
    algorithm_service = AlgorithmService(analytics=analytics, logger=logger)
    visualisation = VisualisationService()
    exporter = ReportExporter()

    return {
        "config": config,
        "loader": loader,
        "cleaner": cleaner,
        "repository": repository,
        "analytics": analytics,
        "algorithm_service": algorithm_service,
        "visualisation": visualisation,
        "exporter": exporter,
        "logger": logger,
    }


def main() -> None:
    """Configure Streamlit page and render the active view."""
    st.set_page_config(
        page_title="Supermarket Basket Data Management and AI-Ready Analytics System",
        layout="wide",
    )

    services = init_services(str(PROJECT_ROOT / "config.json"))
    ui = UserInterface(
        config=services["config"],
        loader=services["loader"],
        cleaner=services["cleaner"],
        repository=services["repository"],
        analytics=services["analytics"],
        algorithm_service=services["algorithm_service"],
        visualisation=services["visualisation"],
        exporter=services["exporter"],
        logger=services["logger"],
    )
    ui.render_current_page()


if __name__ == "__main__":
    main()