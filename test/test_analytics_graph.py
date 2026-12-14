"""Unit and integration tests for BasketAnalytics, ItemCooccurrenceGraph, and AlgorithmService."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from analytics.algorithm_service import AlgorithmService, ItemCooccurrenceGraph
from analytics.basket_analytics import BasketAnalytics
from database.basket_repository import BasketRepository
from database.database_manager import DatabaseManager
from services.activity_logger import ActivityLogger


def _seed_analytics_db(tmp_path: Path) -> tuple[BasketRepository, BasketAnalytics, AlgorithmService]:
    db_manager = DatabaseManager(tmp_path / "analytics_test.db")
    repo = BasketRepository(db_manager=db_manager)
    analytics = BasketAnalytics(db_manager=db_manager)
    logger = ActivityLogger(tmp_path / "logs" / "test.log")
    algo = AlgorithmService(analytics=analytics, logger=logger)

    df = pd.DataFrame(
        [
            {"member_id": 10, "purchase_date": "05/01/2015", "item_description": "milk"},
            {"member_id": 10, "purchase_date": "05/01/2015", "item_description": "bread"},
            {"member_id": 10, "purchase_date": "10/02/2015", "item_description": "milk"},
            {"member_id": 20, "purchase_date": "15/02/2015", "item_description": "milk"},
            {"member_id": 20, "purchase_date": "15/02/2015", "item_description": "soda"},
        ]
    )
    repo.import_cleaned_records(df, file_name="seed.csv", file_hash="seed_hash")
    return repo, analytics, algo


def test_item_cooccurrence_graph_weights_and_confidence() -> None:
    """Verify basket-level deduplication, pair counts, top-K combinations, and confidence (%)."""
    graph = ItemCooccurrenceGraph()
    baskets = [
        ["milk", "milk", "bread"],
        ["milk", "butter"],
        ["milk", "bread"],
    ]
    graph.build_from_baskets(baskets)

    assert graph.get_all_items() == ["bread", "butter", "milk"]

    top_combos = graph.get_top_combinations(k=5)
    assert top_combos[0] == {
        "item_a": "bread",
        "item_b": "milk",
        "co_occurrence_count": 2,
    }

    related_milk = graph.get_related_items("milk", k=5)
    by_item = {row["associated_item"]: row for row in related_milk}
    assert by_item["bread"]["co_occurrence_count"] == 2
    assert by_item["bread"]["confidence_pct"] == 66.67
    assert by_item["butter"]["co_occurrence_count"] == 1
    assert by_item["butter"]["confidence_pct"] == 33.33
    assert graph.get_related_items("nonexistent_item", k=5) == []

    graph.clear()
    assert graph.get_all_items() == []


def test_analytics_queries_and_member_history(tmp_path: Path) -> None:
    """Verify KPIs, active members, member history, item popularity, trends, and size buckets."""
    _, analytics, _ = _seed_analytics_db(tmp_path)

    min_d, max_d = analytics.get_date_bounds()
    assert min_d == "05/01/2015"
    assert max_d == "15/02/2015"

    kpis = analytics.get_dashboard_kpis()
    assert kpis["total_records"] == 5
    assert kpis["unique_members"] == 2
    assert kpis["unique_items"] == 3
    assert kpis["total_baskets"] == 3

    active_df = analytics.get_most_active_members(start_date="01/01/2015", end_date="28/02/2015", top_k=5)
    assert active_df.iloc[0]["member_id"] == 10
    assert int(active_df.iloc[0]["basket_count"]) == 2

    member_hist = analytics.get_member_purchase_history(10)
    assert member_hist is not None
    assert member_hist["total_baskets"] == 2
    assert member_hist["total_item_records"] == 3
    assert analytics.get_member_purchase_history(99999) is None

    pop_top = analytics.get_item_popularity(metric="basket_frequency", ranking="top", top_k=2)
    assert pop_top.iloc[0]["item_description"] == "milk"
    assert int(pop_top.iloc[0]["basket_frequency"]) == 3

    pop_bottom = analytics.get_item_popularity(metric="item_record_frequency", ranking="bottom", top_k=2)
    assert len(pop_bottom) == 2

    monthly_df = analytics.get_basket_activity_trends(granularity="monthly", recent_n_months=1)
    assert len(monthly_df) == 1

    daily_df = analytics.get_basket_activity_trends(granularity="daily")
    assert len(daily_df) == 3

    dist_df = analytics.get_basket_size_distribution(bucket_threshold=2)
    assert "2+" in dist_df["size_bucket"].tolist()


def test_repeat_thresholds_and_lazy_graph_rebuild(tmp_path: Path) -> None:
    """Verify repeat purchase >= thresholds and dirty flag lazy graph rebuild lifecycle."""
    repo, analytics, algo = _seed_analytics_db(tmp_path)

    rep_df = analytics.get_item_repeat_purchases(min_repeat_rate=50.0, min_repeat_count=1)
    assert rep_df["item_description"].tolist() == ["milk"]
    assert float(rep_df.iloc[0]["repeat_purchase_rate"]) == 50.0
    assert int(rep_df.iloc[0]["repeat_purchase_count"]) == 1

    items = algo.get_available_items("01/01/2015", "28/02/2015")
    assert "milk" in items

    combos_df = algo.find_item_combinations("01/01/2015", "28/02/2015", top_k=3)
    assert not combos_df.empty

    fbt_df = algo.get_frequently_bought_together("milk", "01/01/2015", "28/02/2015", top_k=3)
    assert "bread" in fbt_df["associated_item"].tolist()

    # Second call with same range reuses cached graph without rebuilding
    assert algo.ensure_graph_built("01/01/2015", "28/02/2015") is False

    # Marking dirty triggers rebuild on next query
    repo.create_record(10, "10/02/2015", "butter")
    algo.mark_dirty("Added butter to basket")
    assert algo.dirty is True
    assert algo.ensure_graph_built("01/01/2015", "28/02/2015") is True
    assert algo.dirty is False