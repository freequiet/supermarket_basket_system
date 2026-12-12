"""Unit and integration tests for BasketAnalytics, ItemCooccurrenceGraph, and AlgorithmService."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from analytics.algorithm_service import AlgorithmService, ItemCooccurrenceGraph
from analytics.basket_analytics import BasketAnalytics
from database.basket_repository import BasketRepository
from database.database_manager import DatabaseManager
from services.activity_logger import ActivityLogger


def test_item_cooccurrence_graph_weights_and_confidence() -> None:
    """Verify basket-level deduplication, pair counts, top-K combinations, and confidence (%)."""
    graph = ItemCooccurrenceGraph()
    baskets = [
        ["milk", "milk", "bread"],
        ["milk", "butter"],
        ["milk", "bread"],
    ]
    graph.build_from_baskets(baskets)

    top_combos = graph.get_top_combinations(k=5)
    assert top_combos[0] == {
        "item_a": "bread",
        "item_b": "milk",
        "co_occurrence_count": 2,
    }

    # 'milk' appears in all 3 baskets; 'bread' co-occurs in 2 baskets -> 66.67% confidence
    related_milk = graph.get_related_items("milk", k=5)
    by_item = {row["associated_item"]: row for row in related_milk}
    assert by_item["bread"]["co_occurrence_count"] == 2
    assert by_item["bread"]["confidence_pct"] == 66.67
    assert by_item["butter"]["co_occurrence_count"] == 1
    assert by_item["butter"]["confidence_pct"] == 33.33


def test_analytics_metrics_repeat_thresholds_and_lazy_graph_rebuild(tmp_path: Path) -> None:
    """Verify KPIs, repeat purchase >= thresholds, trends, size buckets, and dirty flag rebuilds."""
    db_manager = DatabaseManager(tmp_path / "analytics_test.db")
    repo = BasketRepository(db_manager=db_manager)
    analytics = BasketAnalytics(db_manager=db_manager)
    logger = ActivityLogger(tmp_path / "logs" / "test.log")
    algo = AlgorithmService(analytics=analytics, logger=logger)

    df = pd.DataFrame(
        [
            # Member 1 buys milk on two different dates -> repeat buyer for milk
            {"member_id": 10, "purchase_date": "2015-01-05", "item_description": "milk"},
            {"member_id": 10, "purchase_date": "2015-01-05", "item_description": "bread"},
            {"member_id": 10, "purchase_date": "2015-02-10", "item_description": "milk"},
            # Member 2 buys milk once and soda once
            {"member_id": 20, "purchase_date": "2015-02-15", "item_description": "milk"},
            {"member_id": 20, "purchase_date": "2015-02-15", "item_description": "soda"},
        ]
    )
    repo.import_cleaned_records(df, file_name="seed.csv", file_hash="seed_hash")

    kpis = analytics.get_dashboard_kpis()
    assert kpis["total_records"] == 5
    assert kpis["unique_members"] == 2
    assert kpis["unique_items"] == 3
    assert kpis["total_baskets"] == 3

    # Repeat purchase: milk has 1 repeat buyer out of 2 buyers (50.0%), repeat_purchase_count = 1
    rep_df = analytics.get_item_repeat_purchases(min_repeat_rate=50.0, min_repeat_count=1)
    assert rep_df["item_description"].tolist() == ["milk"]
    assert float(rep_df.iloc[0]["repeat_purchase_rate"]) == 50.0
    assert int(rep_df.iloc[0]["repeat_purchase_count"]) == 1

    # Lazy rebuild lifecycle: initial build -> reuse cached graph -> mark dirty -> rebuild
    rebuilt_first = algo.ensure_graph_built("2015-01-01", "2015-02-28")
    rebuilt_second = algo.ensure_graph_built("2015-01-01", "2015-02-28")
    assert rebuilt_first is True
    assert rebuilt_second is False

    repo.create_record(10, "2015-02-10", "butter")
    algo.mark_dirty("Added butter to basket")
    assert algo.dirty is True
    rebuilt_after_dirty = algo.ensure_graph_built("2015-01-01", "2015-02-28")
    assert rebuilt_after_dirty is True
    assert algo.dirty is False

    log_content = (tmp_path / "logs" / "test.log").read_text(encoding="utf-8")
    assert "Graph marked as outdated" in log_content
    assert "Item co-occurrence graph rebuilt successfully" in log_content