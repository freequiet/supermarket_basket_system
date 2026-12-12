"""Unit tests for ConfigLoader, DataLoader, and DataCleaner."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from data.config_loader import ConfigLoader
from data.data_cleaner import DataCleaner
from data.data_loader import DataLoader


def test_config_loader_defaults_and_custom_file(tmp_path: Path) -> None:
    """Verify default values when missing and custom values when provided."""
    missing_cfg = ConfigLoader(tmp_path / "nonexistent.json").load()
    assert missing_cfg["page_size"] == 20
    assert missing_cfg["default_top_k"] == 10
    assert missing_cfg["date_format"] == "%d-%m-%Y"
    assert "log_level" not in missing_cfg
    assert "log_file" in missing_cfg

    custom_path = tmp_path / "config.json"
    custom_path.write_text(
        '{"database_path": "custom.db", "page_size": 15, "default_top_k": 5, '
        '"date_format": "%d-%m-%Y", "log_file": "logs/custom.log"}',
        encoding="utf-8",
    )
    loaded = ConfigLoader(custom_path).load()
    assert loaded["database_path"] == "custom.db"
    assert loaded["page_size"] == 15
    assert loaded["default_top_k"] == 5
    assert loaded["log_file"] == "logs/custom.log"


def test_config_loader_rejects_invalid_values(tmp_path: Path) -> None:
    """Verify invalid configuration values raise ValueError."""
    bad_path = tmp_path / "bad_config.json"
    bad_path.write_text('{"page_size": 0}', encoding="utf-8")
    with pytest.raises(ValueError, match="page_size"):
        ConfigLoader(bad_path).load()


def test_data_loader_validation_and_hash(tmp_path: Path) -> None:
    """Verify CSV loading, SHA-256 hashing, and error handling for invalid files."""
    loader = DataLoader()

    # Unsupported extension
    txt_file = tmp_path / "sample.txt"
    txt_file.write_text("Member_number,Date,itemDescription\n1,01-01-2015,milk\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file type"):
        loader.load_from_source(txt_file)

    # Empty file
    empty_file = tmp_path / "empty.csv"
    empty_file.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        loader.load_from_source(empty_file)

    # Missing required column
    bad_cols = tmp_path / "missing_col.csv"
    bad_cols.write_text("Member_number,Date\n1001,01-01-2015\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing required columns"):
        loader.load_from_source(bad_cols)

    # Valid CSV + bytes stream with consistent SHA-256 hash
    content = b"Member_number,Date,itemDescription\n1001,01-01-2015,Whole Milk\n"
    expected_hash = loader.compute_bytes_hash(content)
    df, actual_hash = loader.load_from_source(io.BytesIO(content), file_name="valid.csv")
    assert actual_hash == expected_hash
    assert list(df.columns) == ["Member_number", "Date", "itemDescription"]
    assert len(df) == 1


def test_data_cleaner_normalization_validation_and_duplicates() -> None:
    """Verify row cleaning, item normalization, invalid row removal, and duplicate retention."""
    cleaner = DataCleaner(date_format="%d-%m-%Y")
    raw_df = pd.DataFrame(
        {
            "Member_number": ["1001", "1001", "1001", "abc", "1002", ""],
            "Date": ["01-01-2015", "01-01-2015", "01-01-2015", "01-01-2015", "31-02-2015", "02-01-2015"],
            "itemDescription": ["  Whole   Milk ", "whole milk", "bread", "yogurt", "soda", "   "],
        }
    )

    result = cleaner.clean(raw_df)
    # 3 valid rows kept (two identical 'whole milk' rows retained as multiple purchases)
    # 3 invalid rows removed: non-numeric member ID, Feb 31 invalid date, blank member/item
    assert result.total_records == 6
    assert result.invalid_records_removed == 3
    assert result.valid_item_records == 3
    assert result.unique_members == 1
    assert result.total_baskets == 1
    assert result.duplicate_records_detected == 1
    assert result.cleaned_df["item_description"].tolist() == ["whole milk", "whole milk", "bread"]
    assert result.cleaned_df["purchase_date"].tolist() == ["2015-01-01", "2015-01-01", "2015-01-01"]