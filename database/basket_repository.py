"""Repository encapsulating transactional writes, CRUD operations, and record/basket queries."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from database.database_manager import DatabaseManager


class DuplicateFileImportError(Exception):
    """Raised when attempting to import a file whose SHA-256 hash already exists."""


class BasketRepository:
    """Provides atomic database operations for baskets, purchase records, and import history."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db_manager = db_manager
        self.db_manager.create_tables()

    @staticmethod
    def _normalize_item(item_description: str) -> str:
        return re.sub(r"\s+", " ", str(item_description).strip()).lower()

    def is_file_already_imported(self, file_hash: str) -> bool:
        """Return True if a file with the given SHA-256 hash is already recorded in import_history."""
        if not file_hash:
            return False
        with self.db_manager.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM import_history WHERE file_hash = ? LIMIT 1",
                (file_hash,),
            ).fetchone()
        return row is not None

    def _get_or_create_basket(
        self,
        conn: Any,
        member_id: int,
        purchase_date: str,
    ) -> tuple[int, bool]:
        """Get existing basket_id for (member_id, purchase_date) or insert a new one.

        Returns (basket_id, created_new).
        """
        existing = conn.execute(
            """
            SELECT basket_id
            FROM baskets
            WHERE member_id = ? AND purchase_date = ?
            """,
            (member_id, purchase_date),
        ).fetchone()
        if existing is not None:
            return int(existing["basket_id"]), False

        cursor = conn.execute(
            """
            INSERT INTO baskets (member_id, purchase_date)
            VALUES (?, ?)
            """,
            (member_id, purchase_date),
        )
        return int(cursor.lastrowid), True

    def import_cleaned_records(
        self,
        cleaned_df: pd.DataFrame,
        file_name: str,
        file_hash: str,
    ) -> dict[str, int]:
        """Atomically import cleaned records and record file hash to prevent duplicate imports."""
        new_baskets_created = 0
        imported_records = 0

        with self.db_manager.connect() as conn:
            existing_hash = conn.execute(
                "SELECT 1 FROM import_history WHERE file_hash = ?",
                (file_hash,),
            ).fetchone()
            if existing_hash is not None:
                raise DuplicateFileImportError(
                    "This file has already been imported. Please select another file."
                )

            if not cleaned_df.empty:
                for row in cleaned_df.itertuples(index=False):
                    member_id = int(row.member_id)
                    purchase_date = str(row.purchase_date)
                    item_desc = self._normalize_item(str(row.item_description))
                    if not item_desc:
                        continue

                    basket_id, created_new = self._get_or_create_basket(
                        conn=conn,
                        member_id=member_id,
                        purchase_date=purchase_date,
                    )
                    if created_new:
                        new_baskets_created += 1

                    conn.execute(
                        """
                        INSERT INTO purchase_records (basket_id, item_description)
                        VALUES (?, ?)
                        """,
                        (basket_id, item_desc),
                    )
                    imported_records += 1

            conn.execute(
                """
                INSERT INTO import_history (file_name, file_hash)
                VALUES (?, ?)
                """,
                (file_name, file_hash),
            )

        return {
            "imported_records": imported_records,
            "new_baskets_created": new_baskets_created,
        }

    def create_record(
        self,
        member_id: int,
        purchase_date: str,
        item_description: str,
    ) -> dict[str, int | str]:
        """Create a single purchase record, auto-creating/reusing the (member_id, purchase_date) basket."""
        norm_item = self._normalize_item(item_description)
        if not norm_item:
            raise ValueError("Item description cannot be empty.")

        with self.db_manager.connect() as conn:
            basket_id, _ = self._get_or_create_basket(
                conn=conn,
                member_id=int(member_id),
                purchase_date=str(purchase_date),
            )
            cursor = conn.execute(
                """
                INSERT INTO purchase_records (basket_id, item_description)
                VALUES (?, ?)
                """,
                (basket_id, norm_item),
            )
            record_id = int(cursor.lastrowid)

        return {
            "record_id": record_id,
            "basket_id": basket_id,
            "member_id": int(member_id),
            "purchase_date": str(purchase_date),
            "item_description": norm_item,
        }

    def update_record_item(self, record_id: int, new_item_description: str) -> bool:
        """Update only item_description (normalized) for a given record_id."""
        normalized = self._normalize_item(new_item_description)
        if not normalized:
            raise ValueError("Updated item description cannot be empty.")

        with self.db_manager.connect() as conn:
            cursor = conn.execute(
                """
                UPDATE purchase_records
                SET item_description = ?
                WHERE record_id = ?
                """,
                (normalized, int(record_id)),
            )
            return cursor.rowcount > 0

    def delete_record(self, record_id: int) -> dict[str, int | bool]:
        """Delete a purchase record; if its parent basket becomes empty, delete that basket too."""
        with self.db_manager.connect() as conn:
            row = conn.execute(
                "SELECT basket_id FROM purchase_records WHERE record_id = ?",
                (int(record_id),),
            ).fetchone()
            if row is None:
                return {"deleted": False, "basket_id": -1, "basket_deleted": False}

            basket_id = int(row["basket_id"])
            conn.execute(
                "DELETE FROM purchase_records WHERE record_id = ?",
                (int(record_id),),
            )

            remaining = conn.execute(
                "SELECT COUNT(*) AS cnt FROM purchase_records WHERE basket_id = ?",
                (basket_id,),
            ).fetchone()
            basket_deleted = False
            if remaining is not None and int(remaining["cnt"]) == 0:
                conn.execute(
                    "DELETE FROM baskets WHERE basket_id = ?",
                    (basket_id,),
                )
                basket_deleted = True

            return {
                "deleted": True,
                "basket_id": basket_id,
                "basket_deleted": basket_deleted,
            }

    def delete_basket(self, basket_id: int) -> dict[str, int | bool]:
        """Delete an entire basket and all purchase records inside it atomically."""
        with self.db_manager.connect() as conn:
            basket_row = conn.execute(
                "SELECT basket_id FROM baskets WHERE basket_id = ?",
                (int(basket_id),),
            ).fetchone()
            if basket_row is None:
                return {"deleted": False, "records_deleted": 0}

            cnt_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM purchase_records WHERE basket_id = ?",
                (int(basket_id),),
            ).fetchone()
            records_count = int(cnt_row["cnt"]) if cnt_row is not None else 0

            conn.execute(
                "DELETE FROM purchase_records WHERE basket_id = ?",
                (int(basket_id),),
            )
            conn.execute(
                "DELETE FROM baskets WHERE basket_id = ?",
                (int(basket_id),),
            )
            return {"deleted": True, "records_deleted": records_count}

    def search_records(
        self,
        member_id: int | None = None,
        item_keyword: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        min_basket_size: int | None = None,
        max_basket_size: int | None = None,
    ) -> list[dict[str, Any]]:
        """Query purchase records ordered by purchase_date, member_id, and record_id (ASC)."""
        sql = """
            SELECT
                pr.record_id,
                b.basket_id,
                b.member_id,
                b.purchase_date,
                pr.item_description,
                bs.basket_size
            FROM purchase_records pr
            JOIN baskets b ON pr.basket_id = b.basket_id
            JOIN (
                SELECT basket_id, COUNT(*) AS basket_size
                FROM purchase_records
                GROUP BY basket_id
            ) bs ON b.basket_id = bs.basket_id
            WHERE 1=1
        """
        params: list[Any] = []

        if member_id is not None:
            sql += " AND b.member_id = ?"
            params.append(int(member_id))

        if item_keyword and item_keyword.strip():
            norm_kw = self._normalize_item(item_keyword)
            sql += " AND pr.item_description LIKE ?"
            params.append(f"%{norm_kw}%")

        if start_date:
            sql += " AND b.purchase_date >= ?"
            params.append(start_date)

        if end_date:
            sql += " AND b.purchase_date <= ?"
            params.append(end_date)

        if min_basket_size is not None:
            sql += " AND bs.basket_size >= ?"
            params.append(int(min_basket_size))

        if max_basket_size is not None:
            sql += " AND bs.basket_size <= ?"
            params.append(int(max_basket_size))

        sql += " ORDER BY b.purchase_date ASC, b.member_id ASC, pr.record_id ASC"

        with self.db_manager.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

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
        """Query baskets with optional filters (AND semantics) and computed basket_size."""
        sql = """
            SELECT
                b.basket_id,
                b.member_id,
                b.purchase_date,
                COUNT(pr.record_id) AS basket_size
            FROM baskets b
            JOIN purchase_records pr ON b.basket_id = pr.basket_id
            WHERE 1=1
        """
        params: list[Any] = []

        if basket_id is not None:
            sql += " AND b.basket_id = ?"
            params.append(int(basket_id))

        if member_id is not None:
            sql += " AND b.member_id = ?"
            params.append(int(member_id))

        if start_date:
            sql += " AND b.purchase_date >= ?"
            params.append(start_date)

        if end_date:
            sql += " AND b.purchase_date <= ?"
            params.append(end_date)

        if item_keyword and item_keyword.strip():
            norm_kw = self._normalize_item(item_keyword)
            sql += """
                AND EXISTS (
                    SELECT 1
                    FROM purchase_records pr_sub
                    WHERE pr_sub.basket_id = b.basket_id
                      AND pr_sub.item_description LIKE ?
                )
            """
            params.append(f"%{norm_kw}%")

        sql += """
            GROUP BY b.basket_id, b.member_id, b.purchase_date
            HAVING COUNT(pr.record_id) > 0
        """

        if min_basket_size is not None:
            sql += " AND COUNT(pr.record_id) >= ?"
            params.append(int(min_basket_size))

        if max_basket_size is not None:
            sql += " AND COUNT(pr.record_id) <= ?"
            params.append(int(max_basket_size))

        sql += " ORDER BY b.purchase_date ASC, b.member_id ASC, b.basket_id ASC"

        with self.db_manager.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_basket_details(self, basket_id: int) -> list[dict[str, Any]]:
        """Return aggregated item counts within a single basket."""
        with self.db_manager.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    item_description,
                    COUNT(*) AS item_count
                FROM purchase_records
                WHERE basket_id = ?
                GROUP BY item_description
                ORDER BY item_count DESC, item_description ASC
                """,
                (int(basket_id),),
            ).fetchall()
            return [dict(r) for r in rows]