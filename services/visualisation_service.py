"""Matplotlib visualisation service generating crisp, Warwick-purple charts for Streamlit."""

from __future__ import annotations

import matplotlib.pyplot as plt
from matplotlib.figure import Figure
import pandas as pd


class VisualisationService:
    """Builds compact, high-DPI horizontal bar charts, line charts, and histograms."""

    PRIMARY_PURPLE = "#5B2C6F"
    ACCENT_PURPLE = "#7D3C98"
    EDGE_PURPLE = "#4A235A"
    GRID_COLOR = "#E5E7EB"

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
        """Create a compact high-DPI bar chart with optional value labels."""
        fig, ax = plt.subplots(figsize=(6.0, 3.3), dpi=150)

        if df.empty:
            ax.text(
                0.5,
                0.5,
                "No data available for the selected filters.",
                ha="center",
                va="center",
                fontsize=9.5,
                color="#6B7280",
            )
            ax.set_title(title, fontsize=11, fontweight="bold", color="#1F2937", pad=8)
            ax.axis("off")
            fig.tight_layout()
            return fig

        if horizontal:
            plot_df = df.iloc[::-1].reset_index(drop=True)
            y_vals = plot_df[y_col].astype(str)
            x_vals = plot_df[x_col]
            bars = ax.barh(y_vals, x_vals, height=0.62, color=self.PRIMARY_PURPLE)
            ax.set_xlabel(x_label, fontsize=9, color="#374151")
            ax.set_ylabel(y_label, fontsize=9, color="#374151")
            ax.set_title(title, fontsize=11, fontweight="bold", color="#1F2937", pad=8)
            ax.tick_params(axis="both", labelsize=8.5)

            max_x = float(x_vals.max()) if len(x_vals) > 0 else 0.0
            if annotate_values and max_x > 0:
                ax.set_xlim(0, max_x * 1.18)
                for bar in bars:
                    w = bar.get_width()
                    ax.text(
                        w + max_x * 0.02,
                        bar.get_y() + bar.get_height() / 2,
                        f"{int(w) if float(w).is_integer() else round(float(w), 2)}",
                        va="center",
                        ha="left",
                        fontsize=8,
                        color="#1F2937",
                    )
        else:
            x_vals = df[x_col].astype(str)
            y_vals = df[y_col]
            bars = ax.bar(x_vals, y_vals, width=0.58, color=self.PRIMARY_PURPLE)
            ax.set_xlabel(x_label, fontsize=9, color="#374151")
            ax.set_ylabel(y_label, fontsize=9, color="#374151")
            ax.set_title(title, fontsize=11, fontweight="bold", color="#1F2937", pad=8)
            ax.tick_params(axis="both", labelsize=8.5)
            plt.xticks(rotation=30, ha="right")

            max_y = float(y_vals.max()) if len(y_vals) > 0 else 0.0
            if annotate_values and max_y > 0:
                ax.set_ylim(0, max_y * 1.18)
                for bar in bars:
                    h = bar.get_height()
                    ax.text(
                        bar.get_x() + bar.get_width() / 2,
                        h + max_y * 0.02,
                        f"{int(h) if float(h).is_integer() else round(float(h), 2)}",
                        ha="center",
                        va="bottom",
                        fontsize=8,
                        color="#1F2937",
                    )

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(axis="x" if horizontal else "y", linestyle="--", alpha=0.5, color=self.GRID_COLOR)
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
        """Create a compact high-DPI line chart showing basket counts over time."""
        fig, ax = plt.subplots(figsize=(6.8, 3.2), dpi=150)

        if df.empty:
            ax.text(
                0.5,
                0.5,
                "No basket activity data for the selected period.",
                ha="center",
                va="center",
                fontsize=9.5,
                color="#6B7280",
            )
            ax.set_title(title, fontsize=11, fontweight="bold", color="#1F2937", pad=8)
            ax.axis("off")
            fig.tight_layout()
            return fig

        x_vals = df[x_col].astype(str)
        y_vals = df[y_col]

        ax.plot(
            x_vals,
            y_vals,
            marker="o",
            linewidth=1.8,
            markersize=3.8,
            color=self.PRIMARY_PURPLE,
            markerfacecolor=self.ACCENT_PURPLE,
        )
        ax.fill_between(range(len(x_vals)), y_vals, color=self.PRIMARY_PURPLE, alpha=0.08)
        ax.set_title(title, fontsize=11, fontweight="bold", color="#1F2937", pad=8)
        ax.set_xlabel(x_label, fontsize=9, color="#374151")
        ax.set_ylabel(y_label, fontsize=9, color="#374151")
        ax.tick_params(axis="both", labelsize=8.5)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(True, linestyle="--", alpha=0.5, color=self.GRID_COLOR)

        if len(x_vals) > 12:
            step = max(1, len(x_vals) // 12)
            ticks = list(range(0, len(x_vals), step))
            ax.set_xticks(ticks)
            ax.set_xticklabels([x_vals.iloc[i] for i in ticks], rotation=30, ha="right")
        else:
            plt.xticks(rotation=30, ha="right")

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
        """Create a compact high-DPI discrete bar/histogram chart for bucketed basket sizes."""
        fig, ax = plt.subplots(figsize=(6.0, 3.3), dpi=150)

        if df.empty:
            ax.text(
                0.5,
                0.5,
                "No basket size data for the selected range.",
                ha="center",
                va="center",
                fontsize=9.5,
                color="#6B7280",
            )
            ax.set_title(title, fontsize=11, fontweight="bold", color="#1F2937", pad=8)
            ax.axis("off")
            fig.tight_layout()
            return fig

        labels = df[x_col].astype(str)
        counts = df[y_col]
        bars = ax.bar(
            labels,
            counts,
            width=0.58,
            color=self.ACCENT_PURPLE,
            edgecolor=self.EDGE_PURPLE,
            linewidth=0.8,
        )

        ax.set_title(title, fontsize=11, fontweight="bold", color="#1F2937", pad=8)
        ax.set_xlabel(x_label, fontsize=9, color="#374151")
        ax.set_ylabel(y_label, fontsize=9, color="#374151")
        ax.tick_params(axis="both", labelsize=8.5)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(axis="y", linestyle="--", alpha=0.5, color=self.GRID_COLOR)

        max_c = float(counts.max()) if len(counts) > 0 else 0.0
        if max_c > 0:
            ax.set_ylim(0, max_c * 1.18)
            for bar in bars:
                h = bar.get_height()
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    h + max_c * 0.02,
                    f"{int(h)}",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color="#1F2937",
                )

        fig.tight_layout()
        return fig
