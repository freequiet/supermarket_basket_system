"""Repository for transactional batch imports, CRUD operations, and basket queries."""

from __future__ import annotations

import sqlite3
from typing import Any

import pandas as pd
import re

from database.database_manager import DatabaseManager


class DuplicateFileImportError(Exception):
    """Raised when attempting to import a file whose SHA-256 hash already exists."""


class BasketRepository:
    """Encapsulates SQLite persistence for baskets, purchase records, and import history."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db_manager = db_manager
        self.db_manager.create_tables()

    def is_file_already_imported(self, file_hash: str) -> bool:
        """Check whether a given file SHA-256 hash is already recorded in import_history."""
        with self.db_manager.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM import_history WHERE file_hash = ? LIMIT 1;",
                (file_hash,),
            ).fetchone()
            return row is not None

    def import_cleaned_records(
        self,
        cleaned_df: pd.DataFrame,
        file_name: str,
        file_hash: str,
    ) -> dict[str, int]:
        """Atomically import cleaned records: import_history -> baskets -> purchase_records."""
        if self.is_file_already_imported(file_hash):
            raise DuplicateFileImportError(
                f"File '{file_name}' (hash: {file_hash[:12]}...) has already been imported."
            )

        with self.db_manager.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO import_history (file_name, file_hash) VALUES (?, ?);",
                (file_name, file_hash),
            )
            import_id = int(cur.lastrowid)

            existing_rows = conn.execute(
                "SELECT basket_id, member_id, purchase_date FROM baskets;"
            ).fetchall()
            basket_map: dict[tuple[int, str], int] = {
                (int(r["member_id"]), str(r["purchase_date"])): int(r["basket_id"])
                for r in existing_rows
            }

            new_baskets_created = 0
            records_to_insert: list[tuple[int, str, int]] = []

            for row in cleaned_df.itertuples(index=False):
                member_id = int(row.member_id)
                purchase_date = str(row.purchase_date)
                item_description = str(row.item_description)
                key = (member_id, purchase_date)

                basket_id = basket_map.get(key)
                if basket_id is None:
                    b_cur = conn.execute(
                        "INSERT INTO baskets (member_id, purchase_date) VALUES (?, ?);",
                        (member_id, purchase_date),
                    )
                    basket_id = int(b_cur.lastrowid)
                    basket_map[key] = basket_id
                    new_baskets_created += 1

                records_to_insert.append((basket_id, item_description, import_id))

            if records_to_insert:
                conn.executemany(
                    """
                    INSERT INTO purchase_records (basket_id, item_description, import_id)
                    VALUES (?, ?, ?);
                    """,
                    records_to_insert,
                )

            return {
                "import_id": import_id,
                "imported_records": len(records_to_insert),
                "new_baskets_created": new_baskets_created,
            }

    def create_record(
        self,
        member_id: int,
        purchase_date: str,
        item_description: str,
    ) -> dict[str, int]:
        """Create a single purchase record, finding or creating its basket with import_id=NULL."""
        normalized_item =  re.sub(r"\s+", " ", str(item_description).strip()).lower()
        if not normalized_item:
            raise ValueError("Item description cannot be empty.")

        with self.db_manager.transaction() as conn:
            existing = conn.execute(
                """
                SELECT basket_id FROM baskets
                WHERE member_id = ? AND purchase_date = ?;
                """,
                (member_id, purchase_date),
            ).fetchone()

            if existing is not None:
                basket_id = int(existing["basket_id"])
            else:
                cur = conn.execute(
                    """
                    INSERT INTO baskets (member_id, purchase_date)
                    VALUES (?, ?);
                    """,
                    (member_id, purchase_date),
                )
                basket_id = int(cur.lastrowid)

            rec_cur = conn.execute(
                """
                INSERT INTO purchase_records (basket_id, item_description, import_id)
                VALUES (?, ?, NULL);
                """,
                (basket_id, normalized_item),
            )
            return {
                "record_id": int(rec_cur.lastrowid),
                "basket_id": basket_id,
            }

    def search_records(
        self,
        member_id: int | None = None,
        item_keyword: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        min_basket_size: int | None = None,
        max_basket_size: int | None = None,
    ) -> list[dict[str, Any]]:
        """Search purchase records with AND filters including basket size bounds."""
        where_clauses: list[str] = []
        params: list[Any] = []

        if member_id is not None:
            where_clauses.append("b.member_id = ?")
            params.append(member_id)

        if item_keyword and item_keyword.strip():
            where_clauses.append("LOWER(pr.item_description) LIKE ?")
            params.append(f"%{item_keyword.strip().lower()}%")

        if start_date:
            where_clauses.append("b.purchase_date >= ?")
            params.append(start_date)

        if end_date:
            where_clauses.append("b.purchase_date <= ?")
            params.append(end_date)

        having_clauses: list[str] = []
        having_params: list[Any] = []
        if min_basket_size is not None:
            having_clauses.append("COUNT(*) OVER (PARTITION BY b.basket_id) >= ?")
            having_params.append(min_basket_size)
        if max_basket_size is not None:
            having_clauses.append("COUNT(*) OVER (PARTITION BY b.basket_id) <= ?")
            having_params.append(max_basket_size)

        sql = """
        WITH basket_counts AS (
            SELECT
                pr.record_id,
                pr.basket_id,
                b.member_id,
                b.purchase_date,
                pr.item_description,
                COUNT(*) OVER (PARTITION BY pr.basket_id) AS basket_size
            FROM purchase_records AS pr
            JOIN baskets AS b
                ON pr.basket_id = b.basket_id
        )
        SELECT
            record_id,
            basket_id,
            member_id,
            purchase_date,
            item_description,
            basket_size
        FROM basket_counts
        """
        outer_clauses: list[str] = []
        outer_params: list[Any] = []

        # Apply row-level filters inside/after CTE cleanly
        base_conditions: list[str] = []
        base_params: list[Any] = []
        if member_id is not None:
            base_conditions.append("b.member_id = ?")
            base_params.append(member_id)
        if item_keyword and item_keyword.strip():
            base_conditions.append("LOWER(pr.item_description) LIKE ?")
            base_params.append(f"%{item_keyword.strip().lower()}%")
        if start_date:
            base_conditions.append("b.purchase_date >= ?")
            base_params.append(start_date)
        if end_date:
            base_conditions.append("b.purchase_date <= ?")
            base_params.append(end_date)

        where_sql = f"WHERE {' AND '.join(base_conditions)}" if base_conditions else ""

        size_conditions: list[str] = []
        if min_basket_size is not None:
            size_conditions.append("basket_size >= ?")
            outer_params.append(min_basket_size)
        if max_basket_size is not None:
            size_conditions.append("basket_size <= ?")
            outer_params.append(max_basket_size)

        outer_where_sql = f"WHERE {' AND '.join(size_conditions)}" if size_conditions else ""

        # Compute true basket_size per basket_id so filtering by basket_size reflects actual basket size
        query = f"""
        WITH true_basket_sizes AS (
            SELECT basket_id, COUNT(*) AS basket_size
            FROM purchase_records
            GROUP BY basket_id
        )
        SELECT
            pr.record_id,
            pr.basket_id,
            b.member_id,
            b.purchase_date,
            pr.item_description,
            tbs.basket_size
        FROM purchase_records AS pr
        JOIN baskets AS b
            ON pr.basket_id = b.basket_id
        JOIN true_basket_sizes AS tbs
            ON pr.basket_id = tbs.basket_id
        {where_sql}
        {('AND ' + ' AND '.join(size_conditions)) if (where_sql and size_conditions) else outer_where_sql}
        ORDER BY b.purchase_date DESC, pr.basket_id DESC, pr.record_id ASC;
        """

        all_params = base_params + outer_params
        with self.db_manager.connect() as conn:
            rows = conn.execute(query, all_params).fetchall()
            return [dict(r) for r in rows]

    def update_record_item(self, record_id: int, new_item_description: str) -> bool:
        """Update only item_description (normalized) for a given record_id."""
        normalized = re.sub(r"\s+", " ", str(new_item_description).strip()).lower()
        if not normalized:
            raise ValueError("Updated item description cannot be empty.")

        with self.db_manager.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE purchase_records
                SET item_description = ?
                WHERE record_id = ?;
                """,
                (normalized, record_id),
            )
            return cur.rowcount > 0

    def delete_record(self, record_id: int) -> dict[str, Any]:
        """Delete a purchase record and remove its parent basket if no records remain."""
        with self.db_manager.transaction() as conn:
            rec = conn.execute(
                "SELECT record_id, basket_id FROM purchase_records WHERE record_id = ?;",
                (record_id,),
            ).fetchone()
            if rec is None:
                return {"deleted": False, "basket_deleted": False, "basket_id": None}

            basket_id = int(rec["basket_id"])
            conn.execute("DELETE FROM purchase_records WHERE record_id = ?;", (record_id,))

            remaining = conn.execute(
                "SELECT COUNT(*) AS cnt FROM purchase_records WHERE basket_id = ?;",
                (basket_id,),
            ).fetchone()
            basket_deleted = False
            if remaining is not None and int(remaining["cnt"]) == 0:
                conn.execute("DELETE FROM baskets WHERE basket_id = ?;", (basket_id,))
                basket_deleted = True

            return {
                "deleted": True,
                "basket_deleted": basket_deleted,
                "basket_id": basket_id,
            }

    def delete_basket(self, basket_id: int) -> dict[str, Any]:
        """Delete an entire basket and all of its associated purchase records atomically."""
        with self.db_manager.transaction() as conn:
            b_row = conn.execute(
                "SELECT basket_id FROM baskets WHERE basket_id = ?;",
                (basket_id,),
            ).fetchone()
            if b_row is None:
                return {"deleted": False, "records_deleted": 0}

            rec_cur = conn.execute(
                "DELETE FROM purchase_records WHERE basket_id = ?;",
                (basket_id,),
            )
            conn.execute("DELETE FROM baskets WHERE basket_id = ?;", (basket_id,))
            return {
                "deleted": True,
                "records_deleted": int(rec_cur.rowcount),
            }

    def search_baskets(
        self,
        basket_id: int | None = None,
        member_id: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        min_basket_size: int | None = None,
        max_basket_size: int | None = None,
        item_keyword: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search baskets using AND logic across basket ID, member ID, date range, size, and item keyword."""
        where_clauses: list[str] = []
        params: list[Any] = []

        if basket_id is not None:
            where_clauses.append("b.basket_id = ?")
            params.append(basket_id)

        if member_id is not None:
            where_clauses.append("b.member_id = ?")
            params.append(member_id)

        if start_date:
            where_clauses.append("b.purchase_date >= ?")
            params.append(start_date)

        if end_date:
            where_clauses.append("b.purchase_date <= ?")
            params.append(end_date)

        if item_keyword and item_keyword.strip():
            where_clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM purchase_records AS sub_pr
                    WHERE sub_pr.basket_id = b.basket_id
                      AND LOWER(sub_pr.item_description) LIKE ?
                )
                """
            )
            params.append(f"%{item_keyword.strip().lower()}%")

        having_clauses: list[str] = []
        if min_basket_size is not None:
            having_clauses.append("COUNT(pr.record_id) >= ?")
            params.append(min_basket_size)

        if max_basket_size is not None:
            having_clauses.append("COUNT(pr.record_id) <= ?")
            params.append(max_basket_size)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        having_sql = f"HAVING {' AND '.join(having_clauses)}" if having_clauses else ""

        query = f"""
        SELECT
            b.basket_id,
            b.member_id,
            b.purchase_date,
            COUNT(pr.record_id) AS basket_size
        FROM baskets AS b
        JOIN purchase_records AS pr
            ON b.basket_id = pr.basket_id
        {where_sql}
        GROUP BY b.basket_id, b.member_id, b.purchase_date
        {having_sql}
        ORDER BY b.purchase_date DESC, b.basket_id DESC;
        """

        with self.db_manager.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def get_basket_details(self, basket_id: int) -> list[dict[str, Any]]:
        """Return item breakdown and item counts for a specific basket."""
        query = """
        SELECT
            item_description,
            COUNT(*) AS item_count
        FROM purchase_records
        WHERE basket_id = ?
        GROUP BY item_description
        ORDER BY item_count DESC, item_description ASC;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query, (basket_id,)).fetchall()
            return [dict(r) for r in rows]