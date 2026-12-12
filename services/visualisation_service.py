"""Matplotlib visualisation service generating English-labelled charts for Streamlit."""

from __future__ import annotations

import matplotlib.pyplot as plt
from matplotlib.figure import Figure
import pandas as pd


class VisualisationService:
    """Builds horizontal bar charts, line charts, and histograms for basket analytics."""

    def plot_bar_chart(
        self,
        df: pd.DataFrame,
        x_col: str,
        y_col: str,
        title: str,
        x_label: str,
        y_label: str,
        horizontal: bool = True,
        annotate_values: bool = True,
    ) -> Figure:
        """Create a bar chart or horizontal bar chart with optional value labels."""
        fig, ax = plt.subplots(figsize=(8, 4.5))

        if df.empty:
            ax.text(
                0.5,
                0.5,
                "No data available for the selected filters.",
                ha="center",
                va="center",
                fontsize=11,
            )
            ax.set_title(title)
            ax.axis("off")
            fig.tight_layout()
            return fig

        if horizontal:
            # Plot highest value at the top by reversing order
            plot_df = df.iloc[::-1].reset_index(drop=True)
            y_vals = plot_df[y_col].astype(str)
            x_vals = plot_df[x_col]
            bars = ax.barh(y_vals, x_vals, color="#3B82F6")
            ax.set_xlabel(x_label)
            ax.set_ylabel(y_label)
            ax.set_title(title)

            max_x = float(x_vals.max()) if len(x_vals) > 0 else 0.0
            if annotate_values and max_x > 0:
                ax.set_xlim(0, max_x * 1.15)
                for bar in bars:
                    w = bar.get_width()
                    ax.text(
                        w + max_x * 0.02,
                        bar.get_y() + bar.get_height() / 2,
                        f"{int(w) if float(w).is_integer() else w}",
                        va="center",
                        ha="left",
                        fontsize=9,
                    )
        else:
            x_vals = df[x_col].astype(str)
            y_vals = df[y_col]
            bars = ax.bar(x_vals, y_vals, color="#3B82F6")
            ax.set_xlabel(x_label)
            ax.set_ylabel(y_label)
            ax.set_title(title)
            plt.xticks(rotation=35, ha="right")

            max_y = float(y_vals.max()) if len(y_vals) > 0 else 0.0
            if annotate_values and max_y > 0:
                ax.set_ylim(0, max_y * 1.15)
                for bar in bars:
                    h = bar.get_height()
                    ax.text(
                        bar.get_x() + bar.get_width() / 2,
                        h + max_y * 0.02,
                        f"{int(h) if float(h).is_integer() else h}",
                        ha="center",
                        va="bottom",
                        fontsize=9,
                    )

        ax.grid(axis="x" if horizontal else "y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        return fig

    def plot_line_chart(
        self,
        df: pd.DataFrame,
        x_col: str = "period",
        y_col: str = "basket_count",
        title: str = "Basket Activity Over Time",
        x_label: str = "Date / Month",
        y_label: str = "Number of Baskets",
    ) -> Figure:
        """Create a line chart showing basket counts over time (daily or monthly)."""
        fig, ax = plt.subplots(figsize=(9, 4.5))

        if df.empty:
            ax.text(
                0.5,
                0.5,
                "No basket activity data for the selected period.",
                ha="center",
                va="center",
                fontsize=11,
            )
            ax.set_title(title)
            ax.axis("off")
            fig.tight_layout()
            return fig

        x_vals = df[x_col].astype(str)
        y_vals = df[y_col]

        ax.plot(x_vals, y_vals, marker="o", linewidth=2, markersize=4, color="#2563EB")
        ax.set_title(title)
        ax.set_xlabel(x_label)
        ax.set_ylabel(y_label)
        ax.grid(True, linestyle="--", alpha=0.4)

        if len(x_vals) > 12:
            step = max(1, len(x_vals) // 12)
            ticks = list(range(0, len(x_vals), step))
            ax.set_xticks(ticks)
            ax.set_xticklabels([x_vals.iloc[i] for i in ticks], rotation=35, ha="right")
        else:
            plt.xticks(rotation=35, ha="right")

        fig.tight_layout()
        return fig

    def plot_histogram(
        self,
        df: pd.DataFrame,
        x_col: str = "size_bucket",
        y_col: str = "basket_count",
        title: str = "Basket Size Distribution",
        x_label: str = "Number of Item Records per Basket",
        y_label: str = "Number of Baskets",
    ) -> Figure:
        """Create a discrete bar/histogram chart for bucketed basket sizes."""
        fig, ax = plt.subplots(figsize=(8, 4.5))

        if df.empty:
            ax.text(
                0.5,
                0.5,
                "No basket size data for the selected range.",
                ha="center",
                va="center",
                fontsize=11,
            )
            ax.set_title(title)
            ax.axis("off")
            fig.tight_layout()
            return fig

        labels = df[x_col].astype(str)
        counts = df[y_col]
        bars = ax.bar(labels, counts, width=0.65, color="#10B981", edgecolor="#047857")

        ax.set_title(title)
        ax.set_xlabel(x_label)
        ax.set_ylabel(y_label)
        ax.grid(axis="y", linestyle="--", alpha=0.4)

        max_c = float(counts.max()) if len(counts) > 0 else 0.0
        if max_c > 0:
            ax.set_ylim(0, max_c * 1.15)
            for bar in bars:
                h = bar.get_height()
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    h + max_c * 0.02,
                    f"{int(h)}",
                    ha="center",
                    va="bottom",
                    fontsize=9,
                )

        fig.tight_layout()
        return fig