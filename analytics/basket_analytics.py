"""Analytics queries for KPIs, members, items, repeat purchases, trends, and basket sizes."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from typing import Any

import pandas as pd

from database.database_manager import DatabaseManager


def _parse_uk_date(value: object) -> date | None:
    """Parse DD/MM/YYYY (or common fallbacks) into a datetime.date object."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def _fmt_uk_date(dt: date | None, fallback: str = "") -> str:
    """Format a date object as DD/MM/YYYY."""
    return dt.strftime("%d/%m/%Y") if dt is not None else fallback


def _match_date_range(
    raw_date: object,
    start_dt: date | None,
    end_dt: date | None,
) -> bool:
    """Return True if raw_date is within optional [start_dt, end_dt] bounds."""
    if start_dt is None and end_dt is None:
        return True
    dt = _parse_uk_date(raw_date)
    if dt is None:
        return False
    if start_dt is not None and dt < start_dt:
        return False
    if end_dt is not None and dt > end_dt:
        return False
    return True


class BasketAnalytics:
    """Provides SQL-backed analytical aggregations for supermarket basket data."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db_manager = db_manager
        self.db_manager.create_tables()

    def get_date_bounds(self) -> tuple[str | None, str | None]:
        """Return (min_date, max_date) in DD/MM/YYYY format across all baskets."""
        query = "SELECT purchase_date FROM baskets WHERE purchase_date IS NOT NULL;"
        with self.db_manager.connect() as conn:
            rows = conn.execute(query).fetchall()
        dates = [dt for r in rows if (dt := _parse_uk_date(r["purchase_date"])) is not None]
        if not dates:
            return None, None
        return _fmt_uk_date(min(dates)), _fmt_uk_date(max(dates))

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
        start_dt = _parse_uk_date(start_date) if start_date else None
        end_dt = _parse_uk_date(end_date) if end_date else None

        query = """
        SELECT
            b.basket_id,
            b.member_id,
            b.purchase_date,
            COUNT(pr.record_id) AS item_record_count
        FROM baskets AS b
        LEFT JOIN purchase_records AS pr
            ON b.basket_id = pr.basket_id
        GROUP BY b.basket_id, b.member_id, b.purchase_date;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query).fetchall()

        member_baskets: dict[int, set[int]] = defaultdict(set)
        member_items: dict[int, int] = defaultdict(int)
        for r in rows:
            if not _match_date_range(r["purchase_date"], start_dt, end_dt):
                continue
            mid = int(r["member_id"])
            member_baskets[mid].add(int(r["basket_id"]))
            member_items[mid] += int(r["item_record_count"] or 0)

        if not member_baskets:
            return pd.DataFrame(columns=["member_id", "basket_count", "item_record_count"])

        top_members = sorted(
            member_baskets.keys(),
            key=lambda m: (-len(member_baskets[m]), m),
        )[:top_k]

        return pd.DataFrame(
            [
                {
                    "member_id": m,
                    "basket_count": len(member_baskets[m]),
                    "item_record_count": member_items[m],
                }
                for m in top_members
            ]
        )

    def get_member_purchase_history(self, member_id: int) -> dict[str, Any] | None:
        """Return full-history summary and basket-level rows for a specific member_id."""
        with self.db_manager.connect() as conn:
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
                GROUP BY b.basket_id, b.purchase_date;
                """,
                (member_id,),
            ).fetchall()

        if not basket_rows:
            return None

        items_list: list[tuple[date, int, dict[str, Any]]] = []
        total_items = 0
        for r in basket_rows:
            dt = _parse_uk_date(r["purchase_date"]) or date.min
            bid = int(r["basket_id"])
            bsize = int(r["basket_size"] or 0)
            total_items += bsize
            items_list.append(
                (
                    dt,
                    bid,
                    {
                        "basket_id": bid,
                        "purchase_date": _fmt_uk_date(dt, str(r["purchase_date"])),
                        "basket_size": bsize,
                        "items": r["items"],
                    },
                )
            )

        items_list.sort(key=lambda x: (x[0], x[1]), reverse=True)
        valid_dates = [x[0] for x in items_list if x[0] != date.min]

        return {
            "member_id": int(member_id),
            "total_baskets": len(items_list),
            "total_item_records": total_items,
            "first_purchase_date": _fmt_uk_date(min(valid_dates)) if valid_dates else "",
            "last_purchase_date": _fmt_uk_date(max(valid_dates)) if valid_dates else "",
            "history_df": pd.DataFrame(
                [x[2] for x in items_list],
                columns=["basket_id", "purchase_date", "basket_size", "items"],
            ),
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
        start_dt = _parse_uk_date(start_date) if start_date else None
        end_dt = _parse_uk_date(end_date) if end_date else None
        kw = item_keyword.strip().lower() if item_keyword and item_keyword.strip() else None

        query = """
        SELECT
            pr.item_description,
            pr.basket_id,
            b.purchase_date
        FROM purchase_records AS pr
        JOIN baskets AS b
            ON pr.basket_id = b.basket_id;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query).fetchall()

        basket_sets: dict[str, set[int]] = defaultdict(set)
        record_counts: dict[str, int] = defaultdict(int)
        for r in rows:
            if not _match_date_range(r["purchase_date"], start_dt, end_dt):
                continue
            item = str(r["item_description"])
            if kw and kw not in item.lower():
                continue
            basket_sets[item].add(int(r["basket_id"]))
            record_counts[item] += 1

        if not record_counts:
            return pd.DataFrame(
                columns=["item_description", "basket_frequency", "item_record_frequency"]
            )

        reverse = ranking.lower() == "top"
        use_basket = metric == "basket_frequency"
        ordered = sorted(
            record_counts.keys(),
            key=lambda it: (
                -(len(basket_sets[it]) if use_basket else record_counts[it])
                if reverse
                else (len(basket_sets[it]) if use_basket else record_counts[it]),
                it,
            ),
        )[:top_k]

        return pd.DataFrame(
            [
                {
                    "item_description": it,
                    "basket_frequency": len(basket_sets[it]),
                    "item_record_frequency": record_counts[it],
                }
                for it in ordered
            ]
        )

    def get_item_repeat_purchases(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        item_keyword: str | None = None,
        min_repeat_rate: float = 0.0,
        min_repeat_count: int = 0,
    ) -> pd.DataFrame:
        """Compute member-level repeat purchase rate (%) and repeat purchase count within [start_date, end_date]."""
        start_dt = _parse_uk_date(start_date) if start_date else None
        end_dt = _parse_uk_date(end_date) if end_date else None
        kw = item_keyword.strip().lower() if item_keyword and item_keyword.strip() else None

        query = """
        SELECT
            pr.item_description,
            b.member_id,
            b.purchase_date
        FROM purchase_records AS pr
        JOIN baskets AS b
            ON pr.basket_id = b.basket_id;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query).fetchall()

        per_item_member: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        for r in rows:
            if not _match_date_range(r["purchase_date"], start_dt, end_dt):
                continue
            item = str(r["item_description"])
            if kw and kw not in item.lower():
                continue
            per_item_member[item][int(r["member_id"])] += 1

        out_rows: list[dict[str, Any]] = []
        for item, m_counts in per_item_member.items():
            total_buyers = len(m_counts)
            if total_buyers == 0:
                continue
            repeat_buyers = sum(1 for c in m_counts.values() if c >= 2)
            repeat_count = sum(c - 1 for c in m_counts.values() if c >= 2)
            repeat_rate = round((repeat_buyers / total_buyers) * 100.0, 2)
            if repeat_rate >= float(min_repeat_rate) and repeat_count >= int(min_repeat_count):
                out_rows.append(
                    {
                        "item_description": item,
                        "repeat_purchase_rate": repeat_rate,
                        "repeat_purchase_count": repeat_count,
                        "total_buyers": total_buyers,
                        "repeat_buyers": repeat_buyers,
                    }
                )

        if not out_rows:
            return pd.DataFrame(
                columns=[
                    "item_description",
                    "repeat_purchase_rate",
                    "repeat_purchase_count",
                    "total_buyers",
                    "repeat_buyers",
                ]
            )

        out_rows.sort(
            key=lambda x: (-x["repeat_purchase_rate"], -x["repeat_purchase_count"], x["item_description"])
        )
        return pd.DataFrame(out_rows)

    def get_basket_activity_trends(
        self,
        granularity: str = "monthly",
        start_date: str | None = None,
        end_date: str | None = None,
        recent_n_months: int | None = None,
    ) -> pd.DataFrame:
        """Return basket counts aggregated by 'daily' or 'monthly' within optional date bounds."""
        start_dt = _parse_uk_date(start_date) if start_date else None
        end_dt = _parse_uk_date(end_date) if end_date else None

        with self.db_manager.connect() as conn:
            rows = conn.execute("SELECT purchase_date FROM baskets;").fetchall()

        filtered_dates = [
            dt
            for r in rows
            if (dt := _parse_uk_date(r["purchase_date"])) is not None
            and _match_date_range(dt, start_dt, end_dt)
        ]
        if not filtered_dates:
            return pd.DataFrame(columns=["period", "basket_count"])

        if granularity.lower() == "daily":
            day_counts: dict[date, int] = defaultdict(int)
            for dt in filtered_dates:
                day_counts[dt] += 1
            return pd.DataFrame(
                [
                    {"period": _fmt_uk_date(d), "basket_count": day_counts[d]}
                    for d in sorted(day_counts.keys())
                ]
            )

        # Monthly granularity ordered chronologically by (year, month)
        month_counts: dict[tuple[int, int], int] = defaultdict(int)
        for dt in filtered_dates:
            month_counts[(dt.year, dt.month)] += 1

        months_sorted = sorted(month_counts.keys())
        if recent_n_months is not None and recent_n_months > 0:
            months_sorted = months_sorted[-recent_n_months:]

        return pd.DataFrame(
            [
                {
                    "period": f"{m:02d}/{y:04d}",
                    "basket_count": month_counts[(y, m)],
                }
                for y, m in months_sorted
            ]
        )

    def get_basket_size_distribution(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        bucket_threshold: int = 6,
    ) -> pd.DataFrame:
        """Return basket size distribution where sizes >= bucket_threshold are grouped into '<threshold>+'."""
        start_dt = _parse_uk_date(start_date) if start_date else None
        end_dt = _parse_uk_date(end_date) if end_date else None
        threshold = max(2, int(bucket_threshold))
        overflow_label = f"{threshold}+"

        query = """
        SELECT
            b.basket_id,
            b.purchase_date,
            COUNT(pr.record_id) AS item_count
        FROM baskets AS b
        JOIN purchase_records AS pr
            ON b.basket_id = pr.basket_id
        GROUP BY b.basket_id, b.purchase_date;
        """
        with self.db_manager.connect() as conn:
            rows = conn.execute(query).fetchall()

        buckets: dict[tuple[int, str], int] = defaultdict(int)
        for r in rows:
            if not _match_date_range(r["purchase_date"], start_dt, end_dt):
                continue
            cnt = int(r["item_count"] or 0)
            if cnt >= threshold:
                buckets[(threshold, overflow_label)] += 1
            else:
                buckets[(cnt, str(cnt))] += 1

        if not buckets:
            return pd.DataFrame(columns=["size_bucket", "basket_count"])

        return pd.DataFrame(
            [
                {"size_bucket": label, "basket_count": buckets[(order, label)]}
                for order, label in sorted(buckets.keys(), key=lambda k: k[0])
            ]
        )

    def get_baskets_with_items_in_range(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[list[str]]:
        """Retrieve distinct item lists per basket within [start_date, end_date] for graph construction."""
        start_dt = _parse_uk_date(start_date) if start_date else None
        end_dt = _parse_uk_date(end_date) if end_date else None

        query = """
        SELECT
            pr.basket_id,
            b.purchase_date,
            GROUP_CONCAT(DISTINCT pr.item_description) AS distinct_items
        FROM purchase_records AS pr
        JOIN baskets AS b
            ON pr.basket_id = b.basket_id
        GROUP BY pr.basket_id, b.purchase_date;
        """
        baskets: list[list[str]] = []
        with self.db_manager.connect() as conn:
            rows = conn.execute(query).fetchall()
            for r in rows:
                if not _match_date_range(r["purchase_date"], start_dt, end_dt):
                    continue
                raw_items = r["distinct_items"]
                if raw_items:
                    items = [x.strip() for x in str(raw_items).split(",") if x.strip()]
                    if items:
                        baskets.append(items)
        return baskets
