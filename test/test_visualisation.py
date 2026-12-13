"""Unit tests for VisualisationService chart generation."""

from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
import pandas as pd

from services.visualisation_service import VisualisationService


def test_visualisation_bar_line_and_histogram() -> None:
    """Verify chart generation for populated and empty DataFrames across all plot types."""
    vis = VisualisationService()

    # Horizontal & vertical bar charts (populated + empty)
    bar_df = pd.DataFrame({"label": ["item a", "item b"], "count": [12, 5]})
    fig_h = vis.plot_bar_chart(bar_df, "count", "label", "Top Items", "Count", "Item", horizontal=True)
    assert isinstance(fig_h, Figure)
    plt.close(fig_h)

    fig_v = vis.plot_bar_chart(bar_df, "label", "count", "Items Vertical", "Item", "Count", horizontal=False)
    assert isinstance(fig_v, Figure)
    plt.close(fig_v)

    fig_bar_empty = vis.plot_bar_chart(pd.DataFrame(), "count", "label", "Empty Bar", "Count", "Item")
    assert isinstance(fig_bar_empty, Figure)
    plt.close(fig_bar_empty)

    # Line chart (>12 periods to test tick thinning + empty)
    line_df = pd.DataFrame(
        {
            "period": [f"2015-{m:02d}" for m in range(1, 15)],
            "basket_count": list(range(10, 24)),
        }
    )
    fig_line = vis.plot_line_chart(line_df)
    assert isinstance(fig_line, Figure)
    plt.close(fig_line)

    fig_line_empty = vis.plot_line_chart(pd.DataFrame())
    assert isinstance(fig_line_empty, Figure)
    plt.close(fig_line_empty)

    # Histogram (populated + empty)
    hist_df = pd.DataFrame({"size_bucket": ["1", "2", "3+"], "basket_count": [20, 14, 7]})
    fig_hist = vis.plot_histogram(hist_df)
    assert isinstance(fig_hist, Figure)
    plt.close(fig_hist)

    fig_hist_empty = vis.plot_histogram(pd.DataFrame())
    assert isinstance(fig_hist_empty, Figure)
    plt.close(fig_hist_empty)