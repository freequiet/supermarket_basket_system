"""Unit and integration tests for DatabaseManager, BasketRepository CRUD, and ReportExporter."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from database.basket_repository import BasketRepository, DuplicateFileImportError
from database.database_manager import DatabaseManager
from services.report_exporter import ReportExporter


def _build_repo(tmp_path: Path) -> BasketRepository:
    db_manager = DatabaseManager(tmp_path / "test_basket.db")
    return BasketRepository(db_manager=db_manager)


def test_import_basket_grouping_and_duplicate_file_blocking(tmp_path: Path) -> None:
    """Verify same member + same date groups into one basket and duplicate file hash is blocked."""
    repo = _build_repo(tmp_path)
    cleaned_df = pd.DataFrame(
        [
            {"member_id": 1001, "purchase_date": "2015-01-01", "item_description": "whole milk"},
            {"member_id": 1001, "purchase_date": "2015-01-01", "item_description": "bread"},
            {"member_id": 1001, "purchase_date": "2015-01-02", "item_description": "yogurt"},
        ]
    )

    stats = repo.import_cleaned_records(cleaned_df, file_name="batch1.csv", file_hash="hash_001")
    assert stats["imported_records"] == 3
    assert stats["new_baskets_created"] == 2

    with pytest.raises(DuplicateFileImportError):
        repo.import_cleaned_records(cleaned_df, file_name="batch1_copy.csv", file_hash="hash_001")

    baskets = repo.search_baskets(member_id=1001)
    assert len(baskets) == 2
    sizes_by_date = {b["purchase_date"]: b["basket_size"] for b in baskets}
    assert sizes_by_date["2015-01-01"] == 2
    assert sizes_by_date["2015-01-02"] == 1


def test_crud_update_delete_empty_basket_and_delete_basket(tmp_path: Path) -> None:
    """Verify create, update item_description, delete last record removing empty basket, and delete basket."""
    repo = _build_repo(tmp_path)

    r1 = repo.create_record(member_id=2001, purchase_date="2015-03-10", item_description="Apples")
    r2 = repo.create_record(member_id=2001, purchase_date="2015-03-10", item_description="Bananas")
    assert r1["basket_id"] == r2["basket_id"]
    basket_id = r1["basket_id"]

    # Update item description (normalized including collapsing multiple spaces)
    updated = repo.update_record_item(r1["record_id"], "  Red   Apples ")
    assert updated is True
    rows = repo.search_records(member_id=2001)
    items = {row["record_id"]: row["item_description"] for row in rows}
    assert items[r1["record_id"]] == "red apples"

    # Non-existent record update / delete
    assert repo.update_record_item(999999, "pear") is False
    missing_del = repo.delete_record(999999)
    assert missing_del["deleted"] is False

    # Delete first record -> basket still has 1 item
    del1 = repo.delete_record(r1["record_id"])
    assert del1["deleted"] is True
    assert del1["basket_deleted"] is False

    # Delete second (last) record -> empty basket is automatically removed
    del2 = repo.delete_record(r2["record_id"])
    assert del2["deleted"] is True
    assert del2["basket_deleted"] is True
    assert repo.search_baskets(basket_id=basket_id) == []

    # Create another basket and delete the entire basket
    r3 = repo.create_record(member_id=2002, purchase_date="2015-04-01", item_description="milk")
    r4 = repo.create_record(member_id=2002, purchase_date="2015-04-01", item_description="eggs")
    assert r3["basket_id"] == r4["basket_id"]
    b_del = repo.delete_basket(r3["basket_id"])
    assert b_del["deleted"] is True
    assert b_del["records_deleted"] == 2
    assert repo.search_records(member_id=2002) == []
    assert repo.delete_basket(999999)["deleted"] is False


def test_record_and_basket_search_filters_and_exporter(tmp_path: Path) -> None:
    """Verify record/basket search filters (including min/max basket size) and CSV export."""
    repo = _build_repo(tmp_path)
    repo.create_record(3001, "2015-05-01", "whole milk")
    repo.create_record(3001, "2015-05-01", "rolls/buns")
    repo.create_record(3002, "2015-05-02", "whole milk")

    rec_filtered = repo.search_records(
        member_id=3001,
        item_keyword="milk",
        start_date="2015-05-01",
        end_date="2015-05-02",
        min_basket_size=2,
        max_basket_size=2,
    )
    assert len(rec_filtered) == 1
    assert rec_filtered[0]["item_description"] == "whole milk"
    assert rec_filtered[0]["basket_size"] == 2

    matched = repo.search_baskets(
        start_date="2015-05-01",
        end_date="2015-05-02",
        min_basket_size=2,
        max_basket_size=3,
        item_keyword="milk",
    )
    assert len(matched) == 1
    assert matched[0]["member_id"] == 3001
    assert matched[0]["basket_size"] == 2

    details = repo.get_basket_details(matched[0]["basket_id"])
    assert len(details) == 2

    exporter = ReportExporter()
    csv_bytes = exporter.to_csv_bytes(matched)
    csv_text = csv_bytes.decode("utf-8")
    assert "3001" in csv_text
    assert "3002" not in csv_text

    empty_csv = exporter.to_csv_bytes([])
    assert empty_csv.strip() == b""
