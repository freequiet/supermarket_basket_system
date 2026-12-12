"""Analytics queries for KPIs, members, items, repeat purchases, trends, and basket sizes."""

from __future__ import annotations

from typing import Any

import pandas as pd

from database.database_manager import DatabaseManager


class BasketAnalytics:
    """Provides SQL-backed analytical aggregations for supermarket basket data."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db_manager = db_manager
        self.db_manager.create_tables()

    def get_date_bounds(self) -> tuple[str | None, str | None]:
        """Return (min_date, max_date) in YYYY-MM-DD format across all baskets."""
        query = """
        SELECT MIN(purchase_date) AS min_date, MAX(purchase_date) AS max_date
        FROM baskets;
        """
        with self.db_manager.connect() as conn:
            row = conn.execute(query).fetchone()
            if row is None:
                return None, None
            return row["min_date"], row["max_date"]

    def get_dashboard_kpis(self) -> dict[str, int]:
        """Compute global KPI counts from SQLite for the Dashboard."""
        with self.db_manager.connect() as conn:
            total_records = int(
                conn.execute("SELECT COUNT(*) AS cnt FROM purchase_records;").fetchone()["cnt"]
            )
            unique_members = int(
                conn.execute("SELECT COUNT(DISTINCT member_id) AS cnt FROM baskets;").fetchone()["cnt"]
            )
            unique_items = int(
                conn.execute(
                    "SELECT COUNT(DISTINCT item_description) AS cnt FROM purchase_records;"
                ).fetchone()["cnt"]
            )
            total_baskets = int(
                conn.execute("SELECT COUNT(*) AS cnt FROM baskets;").fetchone()["cnt"]
            )

        return {
            "total_records": total_records,
            "unique_members": unique_members,
            "unique_items": unique_items,
            "total_baskets": total_baskets,
        }

    def get_most_active_members(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        top_k: int = 10,
    ) -> pd.DataFrame:
        """Return top-K most active members within [start_date, end_date] ordered by basket_count DESC, member_id ASC."""
        conditions: list[str] = []
        params: list[Any] = []

        if start_date:
            conditions.append("b.purchase_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("b.purchase_date <= ?")
            params.append(end_date)

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        params.append(top_k)

        query = f"""
        SELECT
            b.member_id,
            COUNT(DISTINCT b.basket_id) AS basket_count,
            COUNT(pr.record_id) AS item_record_count
        FROM baskets AS b
        LEFT JOIN purchase_records AS pr
            ON b.basket_id = pr.basket_id
        {where_sql}
        GROUP BY b.member_id
        ORDER BY basket_count DESC, b.member_id ASC
        LIMIT ?;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            if not rows:
                return pd.DataFrame(columns=["member_id", "basket_count", "item_record_count"])
            return pd.DataFrame([dict(r) for r in rows])

    def get_member_purchase_history(self, member_id: int) -> dict[str, Any] | None:
        """Return full-history summary and basket-level rows for a specific member_id."""
        with self.db_manager.connect() as conn:
            summary_row = conn.execute(
                """
                SELECT
                    b.member_id,
                    COUNT(DISTINCT b.basket_id) AS total_baskets,
                    COUNT(pr.record_id) AS total_item_records,
                    MIN(b.purchase_date) AS first_purchase_date,
                    MAX(b.purchase_date) AS last_purchase_date
                FROM baskets AS b
                LEFT JOIN purchase_records AS pr
                    ON b.basket_id = pr.basket_id
                WHERE b.member_id = ?
                GROUP BY b.member_id;
                """,
                (member_id,),
            ).fetchone()

            if summary_row is None or int(summary_row["total_baskets"]) == 0:
                return None

            basket_rows = conn.execute(
                """
                SELECT
                    b.basket_id,
                    b.purchase_date,
                    COUNT(pr.record_id) AS basket_size,
                    GROUP_CONCAT(pr.item_description, ', ') AS items
                FROM baskets AS b
                LEFT JOIN purchase_records AS pr
                    ON b.basket_id = pr.basket_id
                WHERE b.member_id = ?
                GROUP BY b.basket_id, b.purchase_date
                ORDER BY b.purchase_date DESC, b.basket_id DESC;
                """,
                (member_id,),
            ).fetchall()

            history_df = pd.DataFrame(
                [dict(r) for r in basket_rows],
                columns=["basket_id", "purchase_date", "basket_size", "items"],
            )

            return {
                "member_id": int(summary_row["member_id"]),
                "total_baskets": int(summary_row["total_baskets"]),
                "total_item_records": int(summary_row["total_item_records"]),
                "first_purchase_date": str(summary_row["first_purchase_date"]),
                "last_purchase_date": str(summary_row["last_purchase_date"]),
                "history_df": history_df,
            }

    def get_item_popularity(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        metric: str = "basket_frequency",
        ranking: str = "top",
        top_k: int = 10,
        item_keyword: str | None = None,
    ) -> pd.DataFrame:
        """Rank items by basket_frequency or item_record_frequency within a date range."""
        conditions: list[str] = []
        params: list[Any] = []

        if start_date:
            conditions.append("b.purchase_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("b.purchase_date <= ?")
            params.append(end_date)
        if item_keyword and item_keyword.strip():
            conditions.append("LOWER(pr.item_description) LIKE ?")
            params.append(f"%{item_keyword.strip().lower()}%")

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        order_dir = "DESC" if ranking.lower() == "top" else "ASC"
        metric_col = "basket_frequency" if metric == "basket_frequency" else "item_record_frequency"

        params.append(top_k)
        query = f"""
        SELECT
            pr.item_description,
            COUNT(DISTINCT pr.basket_id) AS basket_frequency,
            COUNT(pr.record_id) AS item_record_frequency
        FROM purchase_records AS pr
        JOIN baskets AS b
            ON pr.basket_id = b.basket_id
        {where_sql}
        GROUP BY pr.item_description
        ORDER BY {metric_col} {order_dir}, pr.item_description ASC
        LIMIT ?;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            if not rows:
                return pd.DataFrame(
                    columns=["item_description", "basket_frequency", "item_record_frequency"]
                )
            return pd.DataFrame([dict(r) for r in rows])

    def get_item_repeat_purchases(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        item_keyword: str | None = None,
        min_repeat_rate: float = 0.0,
        min_repeat_count: int = 0,
    ) -> pd.DataFrame:
        """Compute member-level repeat purchase rate (%) and repeat purchase count within [start_date, end_date]."""
        conditions: list[str] = []
        params: list[Any] = []

        if start_date:
            conditions.append("b.purchase_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("b.purchase_date <= ?")
            params.append(end_date)
        if item_keyword and item_keyword.strip():
            conditions.append("LOWER(pr.item_description) LIKE ?")
            params.append(f"%{item_keyword.strip().lower()}%")

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        query = f"""
        WITH member_item_counts AS (
            SELECT
                pr.item_description,
                b.member_id,
                COUNT(*) AS purchase_times
            FROM purchase_records AS pr
            JOIN baskets AS b
                ON pr.basket_id = b.basket_id
            {where_sql}
            GROUP BY pr.item_description, b.member_id
        )
        SELECT
            item_description,
            COUNT(DISTINCT member_id) AS total_buyers,
            COUNT(DISTINCT CASE WHEN purchase_times >= 2 THEN member_id END) AS repeat_buyers,
            COALESCE(SUM(CASE WHEN purchase_times >= 2 THEN (purchase_times - 1) ELSE 0 END), 0) AS repeat_purchase_count,
            CASE
                WHEN COUNT(DISTINCT member_id) > 0
                THEN ROUND(
                    CAST(COUNT(DISTINCT CASE WHEN purchase_times >= 2 THEN member_id END) AS REAL)
                    / CAST(COUNT(DISTINCT member_id) AS REAL) * 100.0,
                    2
                )
                ELSE 0.0
            END AS repeat_purchase_rate
        FROM member_item_counts
        GROUP BY item_description
        HAVING repeat_purchase_rate >= ? AND repeat_purchase_count >= ?
        ORDER BY repeat_purchase_rate DESC, repeat_purchase_count DESC, item_description ASC;
        """
        all_params = params + [float(min_repeat_rate), int(min_repeat_count)]

        with self.db_manager.connect() as conn:
            rows = conn.execute(query, all_params).fetchall()
            if not rows:
                return pd.DataFrame(
                    columns=[
                        "item_description",
                        "repeat_purchase_rate",
                        "repeat_purchase_count",
                        "total_buyers",
                        "repeat_buyers",
                    ]
                )
            df = pd.DataFrame([dict(r) for r in rows])
            return df[
                [
                    "item_description",
                    "repeat_purchase_rate",
                    "repeat_purchase_count",
                    "total_buyers",
                    "repeat_buyers",
                ]
            ]

    def get_basket_activity_trends(
        self,
        granularity: str = "monthly",
        start_date: str | None = None,
        end_date: str | None = None,
        recent_n_months: int | None = None,
    ) -> pd.DataFrame:
        """Return basket counts aggregated by 'daily' or 'monthly' within optional date bounds."""
        conditions: list[str] = []
        params: list[Any] = []

        if start_date:
            conditions.append("purchase_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("purchase_date <= ?")
            params.append(end_date)

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        if granularity.lower() == "daily":
            query = f"""
            SELECT
                purchase_date AS period,
                COUNT(*) AS basket_count
            FROM baskets
            {where_sql}
            GROUP BY purchase_date
            ORDER BY period ASC;
            """
            with self.db_manager.connect() as conn:
                rows = conn.execute(query, params).fetchall()
                if not rows:
                    return pd.DataFrame(columns=["period", "basket_count"])
                return pd.DataFrame([dict(r) for r in rows])

        # Monthly granularity (YYYY-MM)
        query = f"""
        SELECT
            strftime('%Y-%m', purchase_date) AS period,
            COUNT(*) AS basket_count
        FROM baskets
        {where_sql}
        GROUP BY strftime('%Y-%m', purchase_date)
        ORDER BY period ASC;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            if not rows:
                return pd.DataFrame(columns=["period", "basket_count"])
            df = pd.DataFrame([dict(r) for r in rows])
            if recent_n_months is not None and recent_n_months > 0:
                df = df.tail(recent_n_months).reset_index(drop=True)
            return df

    def get_basket_size_distribution(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        bucket_threshold: int = 6,
    ) -> pd.DataFrame:
        """Return basket size distribution where sizes >= bucket_threshold are grouped into '<threshold>+'."""
        conditions: list[str] = []
        params: list[Any] = []

        if start_date:
            conditions.append("b.purchase_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("b.purchase_date <= ?")
            params.append(end_date)

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        threshold = max(2, int(bucket_threshold))
        overflow_label = f"{threshold}+"

        query = f"""
        WITH basket_sizes AS (
            SELECT
                b.basket_id,
                COUNT(pr.record_id) AS item_count
            FROM baskets AS b
            JOIN purchase_records AS pr
                ON b.basket_id = pr.basket_id
            {where_sql}
            GROUP BY b.basket_id
        ),
        bucketed AS (
            SELECT
                CASE
                    WHEN item_count >= ? THEN ?
                    ELSE CAST(item_count AS TEXT)
                END AS size_bucket,
                CASE
                    WHEN item_count >= ? THEN ?
                    ELSE item_count
                END AS sort_order
            FROM basket_sizes
        )
        SELECT
            size_bucket,
            COUNT(*) AS basket_count
        FROM bucketed
        GROUP BY size_bucket, sort_order
        ORDER BY sort_order ASC;
        """
        all_params = params + [threshold, overflow_label, threshold, threshold]

        with self.db_manager.connect() as conn:
            rows = conn.execute(query, all_params).fetchall()
            if not rows:
                return pd.DataFrame(columns=["size_bucket", "basket_count"])
            return pd.DataFrame([dict(r) for r in rows])

    def get_baskets_with_items_in_range(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[list[str]]:
        """Retrieve distinct item lists per basket within [start_date, end_date] for graph construction."""
        conditions: list[str] = []
        params: list[Any] = []

        if start_date:
            conditions.append("b.purchase_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("b.purchase_date <= ?")
            params.append(end_date)

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        query = f"""
        SELECT
            pr.basket_id,
            GROUP_CONCAT(DISTINCT pr.item_description) AS distinct_items
        FROM purchase_records AS pr
        JOIN baskets AS b
            ON pr.basket_id = b.basket_id
        {where_sql}
        GROUP BY pr.basket_id;
        """
        baskets: list[list[str]] = []
        with self.db_manager.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            for r in rows:
                raw_items = r["distinct_items"]
                if raw_items:
                    items = [x.strip() for x in str(raw_items).split(",") if x.strip()]
                    if items:
                        baskets.append(items)
        return baskets