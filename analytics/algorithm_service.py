"""Custom undirected weighted Item Co-occurrence Graph and AlgorithmService with lazy rebuild."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import pandas as pd

from analytics.basket_analytics import BasketAnalytics
from services.activity_logger import ActivityLogger


class ItemCooccurrenceGraph:
    """Adjacency-list representation of an undirected weighted item co-occurrence graph."""

    def __init__(self) -> None:
        # Adjacency map: item -> {neighbor_item: co_occurrence_basket_count}
        self.graph: dict[str, dict[str, int]] = {}
        # Tracks how many distinct baskets contain a given item
        self.item_basket_counts: dict[str, int] = {}

    def clear(self) -> None:
        """Reset all nodes, edges, and item basket counts."""
        self.graph.clear()
        self.item_basket_counts.clear()

    def add_basket(self, items: list[str] | set[str] | tuple[str, ...]) -> None:
        """Update item frequencies and pairwise co-occurrence weights from a single basket."""
        # Deduplicate items within the same basket first
        unique_items = sorted({item.strip() for item in items if item and item.strip()})
        if not unique_items:
            return

        for item in unique_items:
            self.graph.setdefault(item, {})
            self.item_basket_counts[item] = self.item_basket_counts.get(item, 0) + 1

        for item_a, item_b in combinations(unique_items, 2):
            self.graph[item_a][item_b] = self.graph[item_a].get(item_b, 0) + 1
            self.graph[item_b][item_a] = self.graph[item_b].get(item_a, 0) + 1

    def build_from_baskets(self, baskets: list[list[str]]) -> None:
        """Build the co-occurrence graph from a collection of baskets."""
        self.clear()
        for basket in baskets:
            self.add_basket(basket)

    def get_all_items(self) -> list[str]:
        """Return sorted list of all item nodes present in the graph."""
        return sorted(self.graph.keys())

    def get_top_combinations(self, k: int = 10) -> list[dict[str, Any]]:
        """Return top-K unique undirected item pairs ordered by co-occurrence count descending."""
        pairs: list[dict[str, Any]] = []
        seen_pairs: set[tuple[str, str]] = set()

        for item_a, neighbors in self.graph.items():
            for item_b, count in neighbors.items():
                pair_key = (item_a, item_b) if item_a <= item_b else (item_b, item_a)
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    pairs.append(
                        {
                            "item_a": pair_key[0],
                            "item_b": pair_key[1],
                            "co_occurrence_count": int(count),
                        }
                    )

        pairs.sort(
            key=lambda x: (-x["co_occurrence_count"], x["item_a"], x["item_b"])
        )
        return pairs[: max(1, int(k))]

    def get_related_items(self, target_item: str, k: int = 10) -> list[dict[str, Any]]:
        """Return top-K associated items for target_item with co-occurrence count and confidence (%)."""
        normalized_target = target_item.strip()
        if normalized_target not in self.graph:
            return []

        target_basket_count = self.item_basket_counts.get(normalized_target, 0)
        if target_basket_count <= 0:
            return []

        neighbors = self.graph[normalized_target]
        related: list[dict[str, Any]] = []

        for assoc_item, co_count in neighbors.items():
            confidence = round((co_count / target_basket_count) * 100.0, 2)
            related.append(
                {
                    "associated_item": assoc_item,
                    "co_occurrence_count": int(co_count),
                    "confidence_pct": confidence,
                }
            )

        related.sort(
            key=lambda x: (-x["co_occurrence_count"], -x["confidence_pct"], x["associated_item"])
        )
        return related[: max(1, int(k))]


class AlgorithmService:
    """Manages ItemCooccurrenceGraph lifecycle using Lazy Rebuilding + Dirty Flag."""

    def __init__(
        self,
        analytics: BasketAnalytics,
        logger: ActivityLogger | None = None,
    ) -> None:
        self.analytics = analytics
        self.logger = logger
        self.co_occurrence_graph = ItemCooccurrenceGraph()
        self.dirty: bool = True
        self._cached_range: tuple[str | None, str | None] | None = None

    def mark_dirty(self, reason: str = "Data updated") -> None:
        """Mark the in-memory graph as outdated so it will be lazily rebuilt on next use."""
        self.dirty = True
        if self.logger is not None:
            self.logger.info(f"Graph marked as outdated ({reason}).")

    def ensure_graph_built(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> bool:
        """Rebuild the graph only if dirty or if the requested date window changed.

        Returns True if a rebuild occurred, False if an existing graph was reused.
        """
        requested_range = (start_date, end_date)
        if not self.dirty and self._cached_range == requested_range:
            return False

        try:
            baskets = self.analytics.get_baskets_with_items_in_range(
                start_date=start_date,
                end_date=end_date,
            )
            self.co_occurrence_graph.build_from_baskets(baskets)
            self.dirty = False
            self._cached_range = requested_range
            if self.logger is not None:
                self.logger.info(
                    f"Item co-occurrence graph rebuilt successfully for range "
                    f"[{start_date or 'MIN'} to {end_date or 'MAX'}] with "
                    f"{len(self.co_occurrence_graph.graph)} nodes."
                )
            return True
        except Exception as exc:
            if self.logger is not None:
                self.logger.error(f"Failed to rebuild item co-occurrence graph: {exc}")
            raise

    def get_available_items(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[str]:
        """Ensure graph is ready for the date range and return available item names."""
        self.ensure_graph_built(start_date=start_date, end_date=end_date)
        return self.co_occurrence_graph.get_all_items()

    def find_item_combinations(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        top_k: int = 10,
    ) -> pd.DataFrame:
        """Return top-K common item combinations as a DataFrame."""
        self.ensure_graph_built(start_date=start_date, end_date=end_date)
        rows = self.co_occurrence_graph.get_top_combinations(k=top_k)
        if not rows:
            return pd.DataFrame(columns=["item_a", "item_b", "co_occurrence_count"])
        return pd.DataFrame(rows)

    def get_frequently_bought_together(
        self,
        target_item: str,
        start_date: str | None = None,
        end_date: str | None = None,
        top_k: int = 10,
    ) -> pd.DataFrame:
        """Return top-K associated items for a selected item as a DataFrame."""
        self.ensure_graph_built(start_date=start_date, end_date=end_date)
        rows = self.co_occurrence_graph.get_related_items(target_item=target_item, k=top_k)
        if not rows:
            return pd.DataFrame(
                columns=["associated_item", "co_occurrence_count", "confidence_pct"]
            )
        return pd.DataFrame(rows)