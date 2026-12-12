"""Data loader module for reading and validating raw transaction files."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import BinaryIO

import pandas as pd


class DataLoader:
    """Handles file type checking, SHA-256 hashing, column validation, and loading."""

    REQUIRED_COLUMNS: tuple[str, str, str] = (
        "Member_number",
        "Date",
        "itemDescription",
    )
    SUPPORTED_EXTENSIONS: tuple[str, ...] = (".csv", ".xlsx")

    def compute_bytes_hash(self, raw_bytes: bytes) -> str:
        """Return the SHA-256 hex digest of raw file bytes."""
        return hashlib.sha256(raw_bytes).hexdigest()

    def compute_file_hash(self, file_path: str | Path) -> str:
        """Return the SHA-256 hex digest of a file on disk."""
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        return self.compute_bytes_hash(path.read_bytes())

    def validate_extension(self, file_name: str) -> str:
        """Validate supported extension (.csv or .xlsx) and return lowercase suffix."""
        suffix = Path(file_name).suffix.lower()
        if suffix not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type '{suffix}'. Only .csv and .xlsx files are supported."
            )
        return suffix

    def validate_columns(self, df: pd.DataFrame) -> None:
        """Ensure all required columns are present in the loaded DataFrame."""
        missing = [col for col in self.REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {', '.join(missing)}")

    def load_from_source(self, source: str | Path | BinaryIO, file_name: str | None = None) -> tuple[pd.DataFrame, str]:
        """Load data from a file path or file-like object and return (DataFrame, sha256_hash)."""
        resolved_name = file_name if file_name else (str(source) if isinstance(source, (str, Path)) else getattr(source, "name", ""))
        if not resolved_name:
            raise ValueError("Unable to determine file name.")

        suffix = self.validate_extension(resolved_name)

        if isinstance(source, (str, Path)):
            path = Path(source)
            if not path.exists() or not path.is_file():
                raise FileNotFoundError(f"File not found: {path}")
            raw_bytes = path.read_bytes()
        else:
            raw_bytes = source.read()
            if hasattr(source, "seek"):
                source.seek(0)

        if not raw_bytes:
            raise ValueError("Uploaded or selected file is empty.")

        file_hash = self.compute_bytes_hash(raw_bytes)

        try:
            if suffix == ".csv":
                df = pd.read_csv(pd.io.common.BytesIO(raw_bytes), dtype=str, keep_default_na=False)
            else:
                df = pd.read_excel(pd.io.common.BytesIO(raw_bytes), dtype=str, keep_default_na=False)
        except Exception as exc:
            raise ValueError(f"Failed to read file '{resolved_name}': {exc}") from exc

        if df.empty:
            raise ValueError("The file contains no data rows.")

        self.validate_columns(df)
        selected_df = df[list(self.REQUIRED_COLUMNS)].copy()
        return selected_df, file_hash

    def load_csv(self, file_path: str | Path) -> pd.DataFrame:
        """Load a CSV file after validating extension, non-empty content, and required columns."""
        df, _ = self.load_from_source(file_path, file_name=Path(file_path).name)
        return df