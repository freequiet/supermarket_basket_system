import pandas as pd
import plotly.graph_objects as go

from analytics.algorithm_service import ItemCooccurrenceGraph
from services.visualisation_service import VisualisationService


def test_duplicate_item_within_single_basket_counts_once() -> None:
    graph = ItemCooccurrenceGraph()
    graph.add_basket(["whole milk", "whole milk", "other vegetables"])

    combos = graph.get_top_combinations(k=10)
    assert len(combos) == 1
    assert combos[0]["item_a"] == "other vegetables"
    assert combos[0]["item_b"] == "whole milk"
    assert combos[0]["co_occurrence_count"] == 1
    assert graph.item_basket_counts["whole milk"] == 1
    assert graph.item_basket_counts["other vegetables"] == 1


def test_basket_size_distribution_keeps_discrete_category_axis() -> None:
    viz = VisualisationService()
    df = pd.DataFrame(
        {
            "size_bucket": ["2", "3", "6+"],
            "basket_count": [100, 50, 50],
        }
    )

    fig = viz.plot_interactive_basket_size_dist(df)
    assert isinstance(fig, go.Figure)
    assert fig.layout.xaxis.type == "category"
    assert list(fig.layout.xaxis.categoryarray) == ["2", "3", "6+"]


def test_plotly_empty_dataframes_do_not_crash() -> None:
    viz = VisualisationService()
    empty_df = pd.DataFrame()

    assert isinstance(viz.plot_interactive_member_bar(empty_df, top_n=10), go.Figure)
    assert isinstance(
        viz.plot_interactive_item_bar(empty_df, x_col="basket_frequency", title="T", x_label="X"),
        go.Figure,
    )
    assert isinstance(viz.plot_interactive_basket_trends(empty_df, granularity="monthly"), go.Figure)
    assert isinstance(viz.plot_interactive_basket_size_dist(empty_df), go.Figure)