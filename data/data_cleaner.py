"""Data cleaning and validation module for supermarket basket records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any

import pandas as pd


@dataclass
class CleaningResult:
    """Holds cleaned records and summary statistics for Import Preview."""

    cleaned_df: pd.DataFrame
    total_records: int
    invalid_records_removed: int
    valid_item_records: int
    unique_members: int
    total_baskets: int
    duplicate_records_detected: int


class DataCleaner:
    """Cleans and validates row-level member ID, date, and item description values."""

    _MULTI_SPACE_RE = re.compile(r"\s+")

    def __init__(self, date_format: str = "%d-%m-%Y") -> None:
        self.date_format = date_format

    def normalize_item_name(self, raw_item: Any) -> str:
        """Strip whitespace, collapse internal whitespace to single spaces, and lowercase."""
        if raw_item is None or (isinstance(raw_item, float) and pd.isna(raw_item)):
            return ""
        text = str(raw_item).strip()
        if not text:
            return ""
        collapsed = self._MULTI_SPACE_RE.sub(" ", text)
        return collapsed.strip().lower()

    def parse_member_id(self, raw_member: Any) -> int | None:
        """Validate that member ID is a non-negative integer string or number."""
        if raw_member is None or (isinstance(raw_member, float) and pd.isna(raw_member)):
            return None
        text = str(raw_member).strip()
        if not text:
            return None
        # Allow integer strings like "1001" (reject floats/non-digits)
        if not text.isdigit():
            return None
        return int(text)

    def parse_date(self, raw_date: Any) -> str | None:
        """Parse and validate date against configured format, returning ISO YYYY-MM-DD."""
        if raw_date is None or (isinstance(raw_date, float) and pd.isna(raw_date)):
            return None
        text = str(raw_date).strip()
        if not text:
            return None
        try:
            parsed = datetime.strptime(text, self.date_format)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            return None

    def clean(self, df: pd.DataFrame) -> CleaningResult:
        """Clean records row by row, keep duplicate rows, and generate summary stats."""
        total_records = len(df)
        cleaned_rows: list[dict[str, Any]] = []
        invalid_count = 0

        for row in df.itertuples(index=False):
            raw_member = getattr(row, "Member_number", None)
            raw_date = getattr(row, "Date", None)
            raw_item = getattr(row, "itemDescription", None)

            member_id = self.parse_member_id(raw_member)
            purchase_date = self.parse_date(raw_date)
            item_description = self.normalize_item_name(raw_item)

            if member_id is None or purchase_date is None or not item_description:
                invalid_count += 1
                continue

            cleaned_rows.append(
                {
                    "member_id": member_id,
                    "purchase_date": purchase_date,
                    "item_description": item_description,
                }
            )

        if cleaned_rows:
            cleaned_df = pd.DataFrame(
                cleaned_rows,
                columns=["member_id", "purchase_date", "item_description"],
            )
            # Duplicate rows are retained (treated as multiple purchases of the same item),
            # while their count is reported for visibility.
            duplicate_count = int(cleaned_df.duplicated(keep="first").sum())
            unique_members = int(cleaned_df["member_id"].nunique())
            total_baskets = int(
                cleaned_df[["member_id", "purchase_date"]].drop_duplicates().shape[0]
            )
        else:
            cleaned_df = pd.DataFrame(
                columns=["member_id", "purchase_date", "item_description"]
            )
            duplicate_count = 0
            unique_members = 0
            total_baskets = 0

        return CleaningResult(
            cleaned_df=cleaned_df,
            total_records=total_records,
            invalid_records_removed=invalid_count,
            valid_item_records=len(cleaned_df),
            unique_members=unique_members,
            total_baskets=total_baskets,
            duplicate_records_detected=duplicate_count,
        )