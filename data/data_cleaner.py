"""Data cleaning and validation module for supermarket transaction records."""

from __future__ import annotations

from dataclasses import dataclass
import re

import pandas as pd


@dataclass
class CleaningResult:
    """Summary metrics and cleaned DataFrame produced by DataCleaner."""

    total_records: int
    invalid_records_removed: int
    valid_item_records: int
    unique_members: int
    total_baskets: int
    duplicate_records_detected: int
    cleaned_df: pd.DataFrame


class DataCleaner:
    """Cleans, normalizes, and validates raw transaction DataFrames."""

    def __init__(self, date_format: str = "%d/%m/%Y") -> None:
        self.date_format = date_format

    @staticmethod
    def normalize_item_name(raw_item: object) -> str:
        """Trim whitespace, collapse internal spaces, and lowercase item descriptions."""
        if raw_item is None or pd.isna(raw_item):
            return ""
        text = re.sub(r"\s+", " ", str(raw_item).strip()).lower()
        return text

    @staticmethod
    def parse_member_id(raw_member: object) -> int | None:
        """Parse positive integer member IDs; return None if invalid."""
        if raw_member is None or pd.isna(raw_member):
            return None
        if isinstance(raw_member, bool):
            return None
        if isinstance(raw_member, int):
            return raw_member if raw_member > 0 else None
        if isinstance(raw_member, float):
            if raw_member.is_integer() and raw_member > 0:
                return int(raw_member)
            return None

        text = str(raw_member).strip()
        if not text:
            return None
        if re.fullmatch(r"\d+", text):
            val = int(text)
            return val if val > 0 else None
        try:
            fval = float(text)
            if fval.is_integer() and fval > 0:
                return int(fval)
        except ValueError:
            return None
        return None

    def parse_date_to_iso(self, raw_date: object) -> str | None:
        """Parse date string in configured format (default DD/MM/YYYY) into ISO YYYY-MM-DD."""
        if raw_date is None or pd.isna(raw_date):
            return None
        if isinstance(raw_date, pd.Timestamp):
            if pd.isna(raw_date):
                return None
            return raw_date.strftime("%Y-%m-%d")

        text = str(raw_date).strip()
        if not text:
            return None

        formats_to_try = [self.date_format]
        if "%d/%m/%Y" not in formats_to_try:
            formats_to_try.append("%d/%m/%Y")
        if "%d-%m-%Y" not in formats_to_try:
            formats_to_try.append("%d-%m-%Y")

        for fmt in formats_to_try:
            try:
                parsed = pd.to_datetime(text, format=fmt, errors="raise")
                return parsed.strftime("%Y-%m-%d")
            except Exception:
                continue
        return None

    def clean(self, raw_df: pd.DataFrame) -> CleaningResult:
        """Validate and clean raw DataFrame; retain duplicate rows as multiple purchases."""
        total_records = len(raw_df)
        if total_records == 0:
            empty_clean = pd.DataFrame(columns=["member_id", "purchase_date", "item_description"])
            return CleaningResult(
                total_records=0,
                invalid_records_removed=0,
                valid_item_records=0,
                unique_members=0,
                total_baskets=0,
                duplicate_records_detected=0,
                cleaned_df=empty_clean,
            )

        member_col = "Member_number" if "Member_number" in raw_df.columns else "member_id"
        date_col = "Date" if "Date" in raw_df.columns else "purchase_date"
        item_col = "itemDescription" if "itemDescription" in raw_df.columns else "item_description"

        cleaned_rows: list[dict[str, object]] = []
        invalid_count = 0

        for _, row in raw_df.iterrows():
            member_id = self.parse_member_id(row.get(member_col))
            iso_date = self.parse_date_to_iso(row.get(date_col))
            item_desc = self.normalize_item_name(row.get(item_col))

            if member_id is None or iso_date is None or not item_desc:
                invalid_count += 1
                continue

            cleaned_rows.append(
                {
                    "member_id": member_id,
                    "purchase_date": iso_date,
                    "item_description": item_desc,
                }
            )

        if not cleaned_rows:
            empty_clean = pd.DataFrame(columns=["member_id", "purchase_date", "item_description"])
            return CleaningResult(
                total_records=total_records,
                invalid_records_removed=invalid_count,
                valid_item_records=0,
                unique_members=0,
                total_baskets=0,
                duplicate_records_detected=0,
                cleaned_df=empty_clean,
            )

        cleaned_df = pd.DataFrame(cleaned_rows)
        valid_item_records = len(cleaned_df)
        unique_members = int(cleaned_df["member_id"].nunique())
        total_baskets = int(
            cleaned_df[["member_id", "purchase_date"]].drop_duplicates().shape[0]
        )
        duplicate_records_detected = int(cleaned_df.duplicated().sum())

        return CleaningResult(
            total_records=total_records,
            invalid_records_removed=invalid_count,
            valid_item_records=valid_item_records,
            unique_members=unique_members,
            total_baskets=total_baskets,
            duplicate_records_detected=duplicate_records_detected,
            cleaned_df=cleaned_df,
        )
