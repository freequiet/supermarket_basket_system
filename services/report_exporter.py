"""CSV report and filtered data export service."""

from __future__ import annotations

from typing import Any

import pandas as pd


class ReportExporter:
    """Exports full filtered query results or analytical tables to UTF-8 CSV bytes."""

    def to_csv_bytes(self, data: pd.DataFrame | list[dict[str, Any]]) -> bytes:
        """Convert a DataFrame or list of row dicts into CSV bytes (all matching rows)."""
        if isinstance(data, pd.DataFrame):
            df = data
        else:
            df = pd.DataFrame(data)
        return df.to_csv(index=False).encode("utf-8")