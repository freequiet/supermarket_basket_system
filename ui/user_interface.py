"""Streamlit user interface rendering all pages and interactive workflows."""

from __future__ import annotations

from datetime import date, datetime
import math
from typing import Any

import pandas as pd
import streamlit as st

from analytics.algorithm_service import AlgorithmService
from analytics.basket_analytics import BasketAnalytics
from data.data_cleaner import CleaningResult, DataCleaner
from data.data_loader import DataLoader
from database.basket_repository import BasketRepository, DuplicateFileImportError
from services.activity_logger import ActivityLogger
from services.report_exporter import ReportExporter
from services.visualisation_service import VisualisationService


class UserInterface:
    """Renders pages, filters, CRUD controls, charts, and association explorer in Streamlit."""

    MENU_GROUPS: dict[str, tuple[str, ...]] = {
        "Overview": ("Dashboard",),
        "Data Management": (
            "Import Data",
            "Purchase Records Management",
            "Basket Search",
        ),
        "Data Analytics": (
            "Member Analytics",
            "Item Analytics",
            "Basket Analytics",
            "Item Associations",
        ),
    }

    NAV_ITEMS: tuple[str, ...] = tuple(
        page for pages in MENU_GROUPS.values() for page in pages
    )

    CONFIDENCE_TOOLTIP = (
        "Confidence: The percentage of baskets containing the selected item that also "
        "contain the associated item. "
        "Formula: Confidence(A -> B) = Count(A, B) / Count(A) * 100%, "
        "where A = selected item and B = associated item."
    )

    def __init__(
        self,
        config: dict[str, Any],
        loader: DataLoader,
        cleaner: DataCleaner,
        repository: BasketRepository,
        analytics: BasketAnalytics,
        algorithm_service: AlgorithmService,
        visualisation: VisualisationService,
        exporter: ReportExporter,
        logger: ActivityLogger,
    ) -> None:
        self.config = config
        self.loader = loader
        self.cleaner = cleaner
        self.repository = repository
        self.analytics = analytics
        self.algorithm_service = algorithm_service
        self.visualisation = visualisation
        self.exporter = exporter
        self.logger = logger

        self.page_size: int = int(config.get("page_size", 20))
        self.default_top_k: int = int(config.get("default_top_k", 10))

        self._init_session_state()
        self._inject_custom_styles()

    def _inject_custom_styles(self) -> None:
        """Apply cohesive University of Warwick purple styling to cards, headers, and sidebar."""
        st.markdown(
            """
            <style>
            div[data-testid="stMetric"] {
                background-color: #FAF7FC;
                border: 1px solid #E6DCEF;
                border-left: 4px solid #5B2C6F;
                border-radius: 8px;
                padding: 12px 16px;
            }
            div[data-testid="stMetric"] label {
                color: #4A235A;
                font-weight: 600;
            }
            hr {
                margin-top: 1.1rem;
                margin-bottom: 1.1rem;
                border-color: #ECE4F2;
            }
            .sidebar-brand {
                background: linear-gradient(135deg, #5B2C6F 0%, #7D3C98 100%);
                color: #FFFFFF;
                padding: 14px 16px;
                border-radius: 10px;
                margin-bottom: 14px;
            }
            .sidebar-brand h3 {
                margin: 0;
                font-size: 1.05rem;
                font-weight: 700;
                color: #FFFFFF;
            }
            .sidebar-brand p {
                margin: 4px 0 0 0;
                font-size: 0.78rem;
                color: #F3E8FF;
            }
            .menu-group-label {
                font-size: 0.75rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.05em;
                color: #5B2C6F;
                margin-top: 10px;
                margin-bottom: 4px;
            }
            .dup-alert-box {
                background-color: #FEF2F2;
                border: 1px solid #FCA5A5;
                border-left: 4px solid #DC2626;
                color: #991B1B;
                padding: 12px 16px;
                border-radius: 8px;
                margin-top: 10px;
                margin-bottom: 12px;
                white-space: pre-line;
                font-weight: 500;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

    def _init_session_state(self) -> None:
        """Initialize Streamlit session state keys used for navigation and workflows."""
        if "active_page" not in st.session_state:
            st.session_state["active_page"] = "Dashboard"
        if "pending_import" not in st.session_state:
            st.session_state["pending_import"] = None
        if "import_completed_info" not in st.session_state:
            st.session_state["import_completed_info"] = None
        if "last_import_message" not in st.session_state:
            st.session_state["last_import_message"] = None
        if "selected_assoc_item" not in st.session_state:
            st.session_state["selected_assoc_item"] = None
        if "prm_selected_record_id" not in st.session_state:
            st.session_state["prm_selected_record_id"] = None

    def _mark_data_changed(self, reason: str) -> None:
        """Invalidate in-memory graph and clear cached analytics/data state after DB writes."""
        self.algorithm_service.mark_dirty(reason=reason)
        st.cache_data.clear()
            
    def _parse_date(self, date_str: str | None, fallback: date) -> date:
        """Convert a DD/MM/YYYY string into a Python date object."""
        if not date_str:
            return fallback
        text = str(date_str).strip()
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return fallback
        
    def _render_date_range_filter(
        self,
        key_prefix: str,
        default_all_time: bool = True,
    ) -> tuple[str | None, str | None]:
        """Render unified All Time + Start/End Date filter; All Time maps to dataset min-max dates."""
        min_str, max_str = self.analytics.get_date_bounds()
        today = date.today()
        min_bound = self._parse_date(min_str, today)
        max_bound = self._parse_date(max_str, today)
        if min_bound > max_bound:
            min_bound, max_bound = max_bound, min_bound

        all_time_key = f"{key_prefix}_all_time"
        start_key = f"{key_prefix}_start_date"
        end_key = f"{key_prefix}_end_date"

        if all_time_key not in st.session_state:
            st.session_state[all_time_key] = default_all_time
        if start_key not in st.session_state:
            st.session_state[start_key] = min_bound
        if end_key not in st.session_state:
            st.session_state[end_key] = max_bound

        if st.session_state[start_key] < min_bound:
            st.session_state[start_key] = min_bound
        if st.session_state[start_key] > max_bound:
            st.session_state[start_key] = max_bound
        if st.session_state[end_key] < min_bound:
            st.session_state[end_key] = min_bound
        if st.session_state[end_key] > max_bound:
            st.session_state[end_key] = max_bound

        def _on_all_time_toggle() -> None:
            if st.session_state[all_time_key]:
                st.session_state[start_key] = min_bound
                st.session_state[end_key] = max_bound

        col_all, col_start, col_end = st.columns([1.1, 1.5, 1.5])
        with col_all:
            st.checkbox(
                "All Time",
                key=all_time_key,
                on_change=_on_all_time_toggle,
                help="Automatically sets Start Date and End Date to the earliest and latest dates in the dataset.",
            )
        with col_start:
            start_val = st.date_input(
                "Start Date",
                min_value=min_bound,
                max_value=max_bound,
                format="DD/MM/YYYY",
                key=start_key,
            )
        with col_end:
            end_val = st.date_input(
                "End Date",
                min_value=min_bound,
                max_value=max_bound,
                format="DD/MM/YYYY",
                key=end_key,
            )

        if min_str is None or max_str is None:
            return None, None

        if st.session_state[all_time_key]:
            return min_bound.strftime("%d/%m/%Y"), max_bound.strftime("%d/%m/%Y")

        if start_val > end_val:
            st.warning("Start Date is later than End Date; swapping dates for query.")
            start_val, end_val = end_val, start_val

        return start_val.strftime("%d/%m/%Y"), end_val.strftime("%d/%m/%Y")

    def _paginate_dataframe(
        self,
        df: pd.DataFrame,
        key_prefix: str,
    ) -> tuple[pd.DataFrame, int, int]:
        """Slice DataFrame according to configured page_size and return (page_df, page_num, total_pages)."""
        if df.empty:
            return df, 1, 1

        total_rows = len(df)
        total_pages = max(1, math.ceil(total_rows / self.page_size))
        page_key = f"{key_prefix}_page"
        if page_key not in st.session_state:
            st.session_state[page_key] = 1
        if st.session_state[page_key] > total_pages:
            st.session_state[page_key] = total_pages

        page_num = st.number_input(
            f"Page (1 - {total_pages}, {self.page_size} rows per page)",
            min_value=1,
            max_value=total_pages,
            step=1,
            key=page_key,
        )
        start_idx = (int(page_num) - 1) * self.page_size
        end_idx = start_idx + self.page_size
        return df.iloc[start_idx:end_idx].copy(), int(page_num), total_pages

    def render_sidebar(self) -> str:
        """Render Main Menu with grouped navigation buttons in the sidebar."""
        with st.sidebar:
            st.markdown(
                """
                <div class="sidebar-brand">
                    <h3>Supermarket Basket</h3>
                    <p>Data &amp; AI-Ready Analytics</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown("**Main Menu**")

            current_page = st.session_state["active_page"]
            for group_name, pages in self.MENU_GROUPS.items():
                st.markdown(
                    f'<div class="menu-group-label">{group_name}</div>',
                    unsafe_allow_html=True,
                )
                for page_name in pages:
                    is_active = current_page == page_name
                    if st.button(
                        page_name,
                        key=f"nav_btn_{page_name}",
                        type="primary" if is_active else "secondary",
                        use_container_width=True,
                    ):
                        if not is_active:
                            st.session_state["active_page"] = page_name
                            st.rerun()

            return str(st.session_state["active_page"])

    def render_current_page(self) -> None:
        """Dispatch rendering to the currently active page."""
        page = self.render_sidebar()

        if page == "Dashboard":
            self.show_dashboard()
        elif page == "Import Data":
            self.show_import_data()
        elif page == "Purchase Records Management":
            self.show_purchase_records_management()
        elif page == "Basket Search":
            self.show_basket_search()
        elif page == "Member Analytics":
            self.show_member_analytics()
        elif page == "Item Analytics":
            self.show_item_analytics()
        elif page == "Basket Analytics":
            self.show_basket_analytics()    
        elif page == "Item Associations":
            self.show_item_associations()

    # ------------------------------------------------------------------
    # 1. Dashboard (Full dataset line chart + table)
    # ------------------------------------------------------------------
    def show_dashboard(self) -> None:
        """Render four global KPI cards and the full-history monthly basket activity chart & table."""
        st.header("Dashboard")
        st.caption("Global repository overview and full-history monthly basket activity.")

        try:
            kpis = self.analytics.get_dashboard_kpis()
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Records", f"{kpis['total_records']:,}")
            c2.metric("Unique Members", f"{kpis['unique_members']:,}")
            c3.metric("Unique Items", f"{kpis['unique_items']:,}")
            c4.metric("Total Baskets", f"{kpis['total_baskets']:,}")

            st.markdown("---")
            monthly_df = self.analytics.get_basket_activity_trends(
                granularity="monthly",
                recent_n_months=None,
            )
            chart_col, table_col = st.columns([1.45, 1])
            with chart_col:
                fig = self.visualisation.plot_line_chart(
                    df=monthly_df,
                    x_col="period",
                    y_col="basket_count",
                    title="Monthly Basket Activity (All Data in Database)",
                    x_label="Month",
                    y_label="Number of Baskets",
                )
                st.pyplot(fig, use_container_width=True)
            with table_col:
                st.subheader("Monthly Summary (All Data)")
                st.dataframe(
                    monthly_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "period": st.column_config.TextColumn("Month"),
                        "basket_count": st.column_config.NumberColumn("Baskets", format="%d"),
                    },
                )
        except Exception as exc:
            self.logger.error(f"Dashboard error: {exc}")
            st.error(f"Failed to load dashboard data: {exc}")

    # ------------------------------------------------------------------
    # 2. Import Data
    # ------------------------------------------------------------------
    def show_import_data(self) -> None:
        """Render file upload, immediate duplicate check, cleaning preview, and post-import navigation."""
        st.header("Import Data")
        st.caption("Upload CSV or XLSX transaction files (date format: DD/MM/YYYY), preview cleaned summaries, and import.")

        # If just imported, show completion card + "View Imported Records" CTA instead of re-showing uploader
        completed_info = st.session_state.get("import_completed_info")
        if completed_info is not None:
            with st.container(border=True):
                st.success(
                    f"Imported {completed_info['imported_records']:,} records across "
                    f"{completed_info['new_baskets_created']:,} new baskets from '{completed_info['file_name']}'."
                )
                c_btn, c_reset = st.columns([1.4, 1])
                with c_btn:
                    if st.button("View Imported Records", type="primary", use_container_width=True):
                        st.session_state["import_completed_info"] = None
                        st.session_state["pending_import"] = None
                        st.session_state["active_page"] = "Purchase Records Management"
                        st.rerun()
                with c_reset:
                    if st.button("Import Another File", use_container_width=True):
                        st.session_state["import_completed_info"] = None
                        st.session_state["pending_import"] = None
                        st.session_state["last_import_message"] = None
                        st.rerun()
            return

        if st.session_state["last_import_message"]:
            msg_type, msg_text = st.session_state["last_import_message"]
            if msg_type == "success":
                st.success(msg_text)
            elif msg_type == "warning":
                st.warning(msg_text)
            else:
                st.error(msg_text)

        uploaded_file = st.file_uploader(
            "Select a CSV or XLSX transaction file",
            type=["csv", "xlsx"],
            accept_multiple_files=False,
        )

        if uploaded_file is None:
            st.session_state["pending_import"] = None
            return

        file_bytes = uploaded_file.getvalue()
        file_hash = self.loader.compute_bytes_hash(file_bytes)
        already_imported = self.repository.is_file_already_imported(file_hash)

        if already_imported:
            st.session_state["pending_import"] = None
            st.markdown(
                '<div class="dup-alert-box">File Already Imported.\r\n'
                "This file has already been imported into the database. Please select a different file.</div>",
                unsafe_allow_html=True,
            )
            return

        if st.button("Load & Clean Data", type="primary"):
            try:
                raw_df, computed_hash = self.loader.load_from_source(
                    uploaded_file,
                    file_name=uploaded_file.name,
                )
                cleaning_result: CleaningResult = self.cleaner.clean(raw_df)
                st.session_state["pending_import"] = {
                    "file_name": uploaded_file.name,
                    "file_hash": computed_hash,
                    "cleaning_result": cleaning_result,
                }
                st.session_state["last_import_message"] = None
                st.rerun()
            except Exception as exc:
                self.logger.log_import_failure(uploaded_file.name, str(exc))
                st.session_state["pending_import"] = None
                st.error(f"Import failed during loading/cleaning: {exc}")

        pending = st.session_state.get("pending_import")
        if pending is not None and pending.get("file_name") == uploaded_file.name:
            result: CleaningResult = pending["cleaning_result"]
            file_name: str = pending["file_name"]
            pending_hash: str = pending["file_hash"]

            st.markdown("---")
            with st.container(border=True):
                st.subheader("Import Preview")
                st.caption(f"Source file: `{file_name}` | SHA-256: `{pending_hash[:16]}...`")

                m1, m2, m3 = st.columns(3)
                m1.metric("Total Records", f"{result.total_records:,}")
                m2.metric("Invalid Records Removed", f"{result.invalid_records_removed:,}")
                m3.metric("Valid Item Records", f"{result.valid_item_records:,}")

                m4, m5, m6 = st.columns(3)
                m4.metric("Unique Members", f"{result.unique_members:,}")
                m5.metric("Unique Baskets in File", f"{result.total_baskets:,}")
                m6.metric("Additional Duplicate Rows", f"{result.duplicate_records_detected:,}")
                st.caption(
                    "Duplicate records are retained, as they may represent multiple purchases "
                    "of the same item within a basket."
                )

                st.caption("Cleaned Data Preview (First 20 Records)")
                st.dataframe(result.cleaned_df.head(20), use_container_width=True, hide_index=True)

                btn_confirm, btn_cancel = st.columns(2)
                with btn_confirm:
                    if st.button("Confirm & Import", type="primary", use_container_width=True):
                        if self.repository.is_file_already_imported(pending_hash):
                            st.session_state["pending_import"] = None
                            st.session_state["last_import_message"] = (
                                "error",
                                "This file has already been imported. Please select another file.",
                            )
                            st.rerun()

                        try:
                            import_stats = self.repository.import_cleaned_records(
                                cleaned_df=result.cleaned_df,
                                file_name=file_name,
                                file_hash=pending_hash,
                            )
                            self.logger.log_import_success(
                                file_name=file_name,
                                imported_records=import_stats["imported_records"],
                            )
                            self._mark_data_changed(f"Imported file {file_name}")
                            st.session_state["pending_import"] = None
                            st.session_state["last_import_message"] = None
                            st.session_state["import_completed_info"] = {
                                "file_name": file_name,
                                "imported_records": import_stats["imported_records"],
                                "new_baskets_created": import_stats["new_baskets_created"],
                            }
                            st.rerun()
                        except DuplicateFileImportError:
                            self.logger.log_import_failure(
                                file_name,
                                "This file has already been imported. Please select another file.",
                            )
                            st.session_state["pending_import"] = None
                            st.session_state["last_import_message"] = (
                                "error",
                                "This file has already been imported. Please select another file.",
                            )
                            st.rerun()
                        except Exception as db_exc:
                            self.logger.log_import_failure(file_name, str(db_exc))
                            st.session_state["last_import_message"] = (
                                "error",
                                f"Database import failed: {db_exc}",
                            )
                            st.rerun()

                with btn_cancel:
                    if st.button("Cancel", use_container_width=True):
                        st.session_state["pending_import"] = None
                        st.session_state["last_import_message"] = (
                            "warning",
                            f"Import cancelled for '{file_name}'.",
                        )
                        st.rerun()

    # ------------------------------------------------------------------
    # 3. Purchase Records Management
    # ------------------------------------------------------------------
    def show_purchase_records_management(self) -> None:
        """Render CRUD operations, filtering, pagination, row-linked selection, and full CSV export."""
        st.header("Purchase Records Management")
        st.caption("Create, search, update item descriptions, delete records, and export filtered CSVs.")

        with st.expander("Create Purchase Record", expanded=False):
            with st.form("create_record_form", clear_on_submit=True):
                c_mem, c_date, c_item = st.columns([1, 1.2, 2])
                with c_mem:
                    new_member_raw = st.text_input("Member ID (integer)")
                with c_date:
                    new_purchase_date = st.date_input("Purchase Date", value=date.today())
                with c_item:
                    new_item_raw = st.text_input("Item Description")

                submitted_create = st.form_submit_button("Add Record", type="primary")
                if submitted_create:
                    mem_val = self.cleaner.parse_member_id(new_member_raw)
                    norm_item = self.cleaner.normalize_item_name(new_item_raw)
                    if mem_val is None:
                        st.error("Invalid Member ID. Please enter a positive integer.")
                    elif not norm_item:
                        st.error("Item Description cannot be empty.")
                    else:
                        try:
                            created = self.repository.create_record(
                                member_id=mem_val,
                                purchase_date=new_purchase_date.strftime("%d/%m/%Y"),
                                item_description=norm_item,
                            )
                            self.logger.log_record_created(
                                record_id=created["record_id"],
                                basket_id=created["basket_id"],
                            )
                            self._mark_data_changed(f"Created record_id={created['record_id']}")
                            st.success(
                                f"Created record #{created['record_id']} in Basket #{created['basket_id']}."
                            )
                            st.rerun()
                        except Exception as exc:
                            self.logger.error(f"Create record error: {exc}")
                            st.error(f"Failed to create record: {exc}")

        st.markdown("---")
        st.subheader("Search & Filter Purchase Records")

        start_date, end_date = self._render_date_range_filter(
            key_prefix="prm",
            default_all_time=True,
        )

        f1, f2, f3, f4 = st.columns([1.2, 1.5, 1, 1])
        with f1:
            member_filter_raw = st.text_input("Member ID (Exact)", key="prm_member_id")
        with f2:
            keyword_filter = st.text_input("Item Keyword", key="prm_item_keyword")
        with f3:
            min_size_val = st.number_input(
                "Minimum Basket Size",
                min_value=0,
                step=1,
                value=0,
                key="prm_min_size",
                help="Set to 0 for no minimum bound.",
            )
        with f4:
            max_size_raw = st.text_input(
                "Maximum Basket Size",
                value="",
                placeholder="No Maximum",
                key="prm_max_size",
                help="Leave blank for No Maximum.",
            )

        member_id_param: int | None = None
        if member_filter_raw.strip():
            parsed_m = self.cleaner.parse_member_id(member_filter_raw)
            if parsed_m is None:
                st.error("Member ID filter must be a valid integer.")
                return
            member_id_param = parsed_m

        max_size_param: int | None = None
        if max_size_raw.strip():
            parsed_max = self.cleaner.parse_member_id(max_size_raw)
            if parsed_max is None:
                st.error("Maximum Basket Size must be a positive integer or left blank.")
                return
            max_size_param = parsed_max

        min_size_param = int(min_size_val) if int(min_size_val) > 0 else None

        if (
            min_size_param is not None
            and max_size_param is not None
            and min_size_param > max_size_param
        ):
            st.warning("Minimum Basket Size is greater than Maximum Basket Size.")

        try:
            records = self.repository.search_records(
                member_id=member_id_param,
                item_keyword=keyword_filter,
                start_date=start_date,
                end_date=end_date,
                min_basket_size=min_size_param,
                max_basket_size=max_size_param,
            )
        except Exception as exc:
            self.logger.error(f"Search records error: {exc}")
            st.error(f"Failed to query purchase records: {exc}")
            return

        full_df = pd.DataFrame(
            records,
            columns=[
                "record_id",
                "basket_id",
                "member_id",
                "purchase_date",
                "item_description",
                "basket_size",
            ],
        )

        top_bar_left, top_bar_right = st.columns([3, 1])
        with top_bar_left:
            st.write(f"Matching records: **{len(full_df):,}** "
                     "(Sorted by Purchase Date ASC, Member ID ASC, Record ID ASC)")
        with top_bar_right:
            csv_bytes = self.exporter.to_csv_bytes(full_df)
            st.download_button(
                label="Export CSV (All Matching)",
                data=csv_bytes,
                file_name="filtered_purchase_records.csv",
                mime="text/csv",
                use_container_width=True,
            )

        page_df, _, _ = self._paginate_dataframe(full_df, key_prefix="prm_table")
        table_event = st.dataframe(
            page_df,
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="prm_grid_selection",
            column_config={
                "record_id": st.column_config.NumberColumn("Record ID", format="%d"),
                "basket_id": st.column_config.NumberColumn("Basket ID", format="%d"),
                "member_id": st.column_config.NumberColumn("Member ID", format="%d"),
                "purchase_date": st.column_config.TextColumn("Purchase Date"),
                "item_description": st.column_config.TextColumn("Item Description"),
                "basket_size": st.column_config.NumberColumn("Basket Size", format="%d"),
            },
        )

        # Sync selected row from table into Select Record ID
        selected_rows = (
            table_event.selection.rows
            if hasattr(table_event, "selection") and table_event.selection is not None
            else []
        )
        if selected_rows and not page_df.empty:
            clicked_idx = selected_rows[0]
            if 0 <= clicked_idx < len(page_df):
                clicked_rec_id = int(page_df.iloc[clicked_idx]["record_id"])
                st.session_state["prm_selected_record_id"] = clicked_rec_id
                st.session_state["prm_select_id"] = clicked_rec_id

        if not full_df.empty:
            st.markdown("---")
            st.subheader("Update or Delete a Record")
            record_ids = full_df["record_id"].astype(int).tolist()

            if (
                st.session_state.get("prm_selected_record_id") not in record_ids
            ):
                st.session_state["prm_selected_record_id"] = record_ids[0]
            if "prm_select_id" not in st.session_state or st.session_state["prm_select_id"] not in record_ids:
                st.session_state["prm_select_id"] = st.session_state["prm_selected_record_id"]

            selected_rec_id = int(
                st.selectbox(
                    "Select Record ID (click a table row above or choose here)",
                    options=record_ids,
                    key="prm_select_id",
                )
            )
            st.session_state["prm_selected_record_id"] = selected_rec_id

            current_row = full_df[full_df["record_id"] == selected_rec_id].iloc[0]
            old_item_desc = str(current_row["item_description"])
            current_basket_id = int(current_row["basket_id"])

            st.info(
                f"**Selected Record ID:** `{selected_rec_id}`  |  "
                f"**Basket ID:** `{current_basket_id}`  |  "
                f"**Current Item Description:** `{old_item_desc}`"
            )

            u_col, d_col = st.columns([2, 1])
            with u_col:
                with st.container(border=True):
                    st.markdown(f"**Current Item Description:** `{old_item_desc}`")
                    updated_item_raw = st.text_input(
                        "New Item Description (only item description can be updated)",
                        value=old_item_desc,
                        key=f"prm_new_item_{selected_rec_id}",
                    )
                    norm_preview = self.cleaner.normalize_item_name(updated_item_raw)
                    norm_old = self.cleaner.normalize_item_name(old_item_desc)
                    is_same_name = norm_preview == norm_old
                    is_empty = not norm_preview

                    if is_same_name:
                        st.caption("Update button is disabled because the new item description matches the current one.")
                    elif is_empty:
                        st.caption("Update button is disabled because the new item description is empty.")

                    if st.button(
                        "Update Item Description",
                        type="primary",
                        disabled=(is_same_name or is_empty),
                        key=f"prm_btn_update_{selected_rec_id}",
                    ):
                        try:
                            ok = self.repository.update_record_item(
                                record_id=selected_rec_id,
                                new_item_description=norm_preview,
                            )
                            if ok:
                                self.logger.log_record_updated(
                                    record_id=selected_rec_id,
                                    old_item=old_item_desc,
                                    new_item=norm_preview,
                                )
                                self._mark_data_changed(f"Updated record_id={selected_rec_id}")
                                st.success(f"Updated Record #{selected_rec_id} to '{norm_preview}'.")
                                st.rerun()
                            else:
                                st.warning(f"Record #{selected_rec_id} not found.")
                        except Exception as exc:
                            self.logger.error(f"Update record error: {exc}")
                            st.error(f"Update failed: {exc}")
                        
            with d_col:
                st.warning(
                    f"You are about to delete Record {selected_rec_id} ({old_item_desc}) from Basket {current_basket_id}."
                )
                confirm_del = st.checkbox(
                    "Confirm deletion of this record",
                    key="prm_confirm_delete",
                )
                if st.button("Delete Record", type="secondary", disabled=not confirm_del):
                    try:
                        del_res = self.repository.delete_record(selected_rec_id)
                        if del_res["deleted"]:
                            self.logger.log_record_deleted(
                                record_id=selected_rec_id,
                                basket_id=int(del_res["basket_id"]),
                                basket_deleted=bool(del_res["basket_deleted"]),
                            )
                            self._mark_data_changed(f"Deleted record_id={selected_rec_id}")
                            extra = (
                                " Empty parent basket was also removed."
                                if del_res["basket_deleted"]
                                else ""
                            )
                            st.success(f"Deleted Record #{selected_rec_id}.{extra}")
                            st.rerun()
                        else:
                            st.warning(f"Record #{selected_rec_id} not found.")
                    except Exception as exc:
                        self.logger.error(f"Delete record error: {exc}")
                        st.error(f"Delete failed: {exc}")

    # ------------------------------------------------------------------
    # 4. Basket Search & Basket Details + Delete Entire Basket
    # ------------------------------------------------------------------
    def show_basket_search(self) -> None:
        """Render basket-level search, row-linked basket details, summary banner, and basket deletion."""
        st.header("Basket Search")
        st.caption("Inspect shopping baskets, view item breakdowns, or delete an entire basket.")

        start_date, end_date = self._render_date_range_filter(
            key_prefix="bs",
            default_all_time=True,
        )

        c1, c2, c3, c4, c5 = st.columns([1.1, 1.1, 1, 1, 1.4])
        with c1:
            basket_id_raw = st.text_input("Basket ID (Exact)", key="bs_basket_id")
        with c2:
            member_id_raw = st.text_input("Member ID (Exact)", key="bs_member_id")
        with c3:
            min_size_val = st.number_input(
                "Minimum Basket Size",
                min_value=0,
                step=1,
                value=0,
                key="bs_min_size",
            )
        with c4:
            max_size_raw = st.text_input(
                "Maximum Basket Size",
                value="",
                placeholder="No Maximum",
                key="bs_max_size",
                help="Leave blank for no upper limit.",
            )
        with c5:
            item_keyword_raw = st.text_input("Item Keyword", key="bs_item_keyword")

        basket_id_param: int | None = None
        if basket_id_raw.strip():
            parsed_b = self.cleaner.parse_member_id(basket_id_raw)
            if parsed_b is None:
                st.error("Basket ID must be a valid positive integer.")
                return
            basket_id_param = parsed_b

        member_id_param: int | None = None
        if member_id_raw.strip():
            parsed_m = self.cleaner.parse_member_id(member_id_raw)
            if parsed_m is None:
                st.error("Member ID must be a valid positive integer.")
                return
            member_id_param = parsed_m

        max_size_param: int | None = None
        if max_size_raw.strip():
            parsed_max = self.cleaner.parse_member_id(max_size_raw)
            if parsed_max is None:
                st.error("Maximum Basket Size must be a positive integer or left blank.")
                return
            max_size_param = parsed_max

        min_size_param = int(min_size_val) if int(min_size_val) > 0 else None

        try:
            baskets = self.repository.search_baskets(
                basket_id=basket_id_param,
                member_id=member_id_param,
                start_date=start_date,
                end_date=end_date,
                min_basket_size=min_size_param,
                max_basket_size=max_size_param,
                item_keyword=item_keyword_raw,
            )
        except Exception as exc:
            self.logger.error(f"Basket search error: {exc}")
            st.error(f"Failed to search baskets: {exc}")
            return

        baskets_df = pd.DataFrame(
            baskets,
            columns=["basket_id", "member_id", "purchase_date", "basket_size"],
        )

        left_info, right_exp = st.columns([3, 1])
        with left_info:
            st.write(
                f"Matching baskets: **{len(baskets_df):,}** "
                "(Sorted by Purchase Date ASC, Member ID ASC, Basket ID ASC)"
            )
        with right_exp:
            st.download_button(
                label="Export CSV (All Matching)",
                data=self.exporter.to_csv_bytes(baskets_df),
                file_name="filtered_baskets.csv",
                mime="text/csv",
                use_container_width=True,
            )

        page_df, _, _ = self._paginate_dataframe(baskets_df, key_prefix="bs_table")
        table_event = st.dataframe(
            page_df,
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="bs_grid_selection",
            column_config={
                "basket_id": st.column_config.NumberColumn("Basket ID", format="%d"),
                "member_id": st.column_config.NumberColumn("Member ID", format="%d"),
                "purchase_date": st.column_config.TextColumn("Purchase Date"),
                "basket_size": st.column_config.NumberColumn("Basket Size", format="%d"),
            },
        )

        selected_rows = (
            table_event.selection.rows
            if hasattr(table_event, "selection") and table_event.selection is not None
            else []
        )
        if selected_rows and not page_df.empty:
            clicked_idx = selected_rows[0]
            if 0 <= clicked_idx < len(page_df):
                clicked_basket_id = int(page_df.iloc[clicked_idx]["basket_id"])
                st.session_state["bs_detail_id"] = clicked_basket_id

        if not baskets_df.empty:
            st.markdown("---")
            st.subheader("Basket Details & Basket Deletion")
            basket_ids = baskets_df["basket_id"].astype(int).tolist()
            if "bs_detail_id" not in st.session_state or st.session_state["bs_detail_id"] not in basket_ids:
                st.session_state["bs_detail_id"] = basket_ids[0]

            chosen_basket_id = int(
                st.selectbox(
                    "Select a Basket ID to view item details (or click a row in the table above)",
                    options=basket_ids,
                    key="bs_detail_id",
                )
            )

            selected_basket_row = baskets_df[baskets_df["basket_id"] == chosen_basket_id].iloc[0]
            sel_member_id = int(selected_basket_row["member_id"])
            sel_purchase_date = str(selected_basket_row["purchase_date"])
            sel_basket_size = int(selected_basket_row["basket_size"])

            st.info(
                f"Basket #{chosen_basket_id} | Member #{sel_member_id} | "
                f"Date: {sel_purchase_date} | {sel_basket_size} Items"
            )

            details = self.repository.get_basket_details(chosen_basket_id)
            details_df = pd.DataFrame(details, columns=["item_description", "item_count"])
            st.dataframe(
                details_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "item_description": st.column_config.TextColumn("Item Description"),
                    "item_count": st.column_config.NumberColumn("Item Count", format="%d"),
                },
            )

            confirm_basket_del = st.checkbox(
                f"Confirm deletion of entire Basket #{chosen_basket_id} and all its items",
                key="bs_confirm_delete",
            )
            if st.button("Delete Entire Basket", disabled=not confirm_basket_del):
                try:
                    del_res = self.repository.delete_basket(chosen_basket_id)
                    if del_res["deleted"]:
                        self.logger.log_basket_deleted(
                            basket_id=chosen_basket_id,
                            records_deleted=int(del_res["records_deleted"]),
                        )
                        self._mark_data_changed(f"Deleted basket_id={chosen_basket_id}")
                        st.success(
                            f"Deleted Basket #{chosen_basket_id} ({del_res['records_deleted']} records removed)."
                        )
                        st.rerun()
                    else:
                        st.warning(f"Basket #{chosen_basket_id} not found.")
                except Exception as exc:
                    self.logger.error(f"Delete basket error: {exc}")
                    st.error(f"Failed to delete basket: {exc}")

    # ------------------------------------------------------------------
    # 5. Member Analytics (Merged: Most Active Members + Purchase History)
    # ------------------------------------------------------------------
    def show_member_analytics(self) -> None:
        """Render interactive Most Active Members bar chart linked to full Member Purchase History."""
        st.header("Member Analytics")
        st.caption(
            "Identify top active members by basket count and click any bar to inspect their complete purchase history."
        )

        # ---- Section 1: Most Active Members ----
        st.subheader("Most Active Members")
        start_date, end_date = self._render_date_range_filter(
            key_prefix="ma",
            default_all_time=True,
        )

        top_n = int(
            st.selectbox(
                "Top N",
                options=[10, 20, 50],
                index=0,
                key="ma_top_n",
            )
        )

        if "ma_member_id_input" not in st.session_state:
            st.session_state["ma_member_id_input"] = ""
        if "ma_last_chart_selection" not in st.session_state:
            st.session_state["ma_last_chart_selection"] = None

        try:
            active_df = self.analytics.get_most_active_members(
                start_date=start_date,
                end_date=end_date,
                top_k=top_n,
            )
            fig = self.visualisation.plot_interactive_member_bar(
                df=active_df,
                top_n=top_n,
            )
            chart_event = st.plotly_chart(
                fig,
                use_container_width=True,
                on_select="rerun",
                selection_mode="points",
                key="ma_active_members_chart",
            )

            selected_points = []
            if hasattr(chart_event, "selection") and chart_event.selection is not None:
                selected_points = chart_event.selection.get("points", [])
            elif isinstance(chart_event, dict):
                selected_points = chart_event.get("selection", {}).get("points", [])

            if selected_points:
                point = selected_points[0]
                clicked_member: int | None = None
                if "customdata" in point and point["customdata"] is not None:
                    raw_cd = point["customdata"]
                    clicked_member = int(raw_cd[0] if isinstance(raw_cd, list) else raw_cd)
                elif "y" in point and point["y"] is not None:
                    y_text = str(point["y"]).replace("Member #", "").strip()
                    clicked_member = self.cleaner.parse_member_id(y_text)

                point_idx = point.get("point_index")
                current_selection_sig = (point_idx, clicked_member)

                if (
                    clicked_member is not None
                    and current_selection_sig != st.session_state["ma_last_chart_selection"]
                ):
                    st.session_state["ma_last_chart_selection"] = current_selection_sig
                    st.session_state["ma_member_id_input"] = str(clicked_member)
                    st.rerun()
            else:
                st.session_state["ma_last_chart_selection"] = None
        except Exception as exc:
            self.logger.error(f"Member analytics chart error: {exc}")
            st.error(f"Failed to load most active members: {exc}")

        # ---- Section 2: Member Purchase History ----
        st.markdown("---")
        st.subheader("Member Purchase History")
        st.info("Showing complete purchase history for the selected member (all dates).")

        member_query_raw = st.text_input(
            "Member ID (Exact Search)",
            key="ma_member_id_input",
            placeholder="Click a bar above or enter a Member ID (e.g., 1379)",
        )

        if not member_query_raw.strip():
            st.caption("Select a member from the chart above or enter a Member ID to view purchase history.")
            return

        parsed_member = self.cleaner.parse_member_id(member_query_raw)
        if parsed_member is None:
            st.warning("Member not found.")
            return

        try:
            data = self.analytics.get_member_purchase_history(parsed_member)
        except Exception as exc:
            self.logger.error(f"Member purchase history error: {exc}")
            st.error(f"Failed to retrieve member purchase history: {exc}")
            return

        if data is None:
            st.warning("Member not found.")
            return

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Baskets", f"{data['total_baskets']:,}")
        m2.metric("Total Item Records", f"{data['total_item_records']:,}")
        m3.metric("First Purchase Date", str(data["first_purchase_date"]))
        m4.metric("Last Purchase Date", str(data["last_purchase_date"]))

        history_df: pd.DataFrame = data["history_df"]
        page_df, _, _ = self._paginate_dataframe(history_df, key_prefix="ma_history_table")
        st.dataframe(
            page_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "basket_id": st.column_config.NumberColumn("Basket ID", format="%d"),
                "purchase_date": st.column_config.TextColumn("Purchase Date"),
                "basket_size": st.column_config.NumberColumn("Basket Size", format="%d"),
                "items": st.column_config.TextColumn("Items"),
            },
        )
        st.download_button(
            label="Export CSV",
            data=self.exporter.to_csv_bytes(history_df),
            file_name=f"member_{parsed_member}_history.csv",
            mime="text/csv",
        )
        
    # ------------------------------------------------------------------
    # 6. Item Analytics (Merged: Item Popularity + Item Repeat Purchases)
    # ------------------------------------------------------------------
    def show_item_analytics(self) -> None:
        """Render shared date filter, interactive Item Popularity bar chart, and linked Item Repeat Purchases."""
        st.header("Item Analytics")
        st.caption("Explore item popularity and repeat purchasing behaviour.")

        # ---- Part 1: Shared Date Filter ----
        start_date, end_date = self._render_date_range_filter(
            key_prefix="ia_shared",
            default_all_time=True,
        )

        if "ia_repeat_keyword" not in st.session_state:
            st.session_state["ia_repeat_keyword"] = ""
        if "ia_last_bar_selection" not in st.session_state:
            st.session_state["ia_last_bar_selection"] = None            
        if "ia_chart_nonce" not in st.session_state:
            st.session_state["ia_chart_nonce"] = 0

        # ---- Part 2: Item Popularity ----
        st.markdown("---")
        st.subheader("Item Popularity")

        c1, c2, c3 = st.columns([1.1, 1.9, 1.5])
        with c1:
            ranking_choice = st.radio(
                "Ranking",
                options=["Top 10", "Bottom 10"],
                horizontal=True,
                key="ia_pop_ranking",
            )
        with c2:
            metric_choice = st.radio(
                "Frequency Metric",
                options=["Basket Frequency", "Item Record Frequency"],
                horizontal=True,
                key="ia_pop_metric",
            )
            st.caption(
                "Basket Frequency: distinct baskets containing the item. "
                "Item Record Frequency: total records for the item."
            )
        with c3:
            pop_keyword_val = st.text_input("Item Keyword (Optional)", key="ia_pop_keyword")

        metric_key = (
            "basket_frequency" if metric_choice == "Basket Frequency" else "item_record_frequency"
        )
        ranking_key = "top" if ranking_choice == "Top 10" else "bottom"

        try:
            pop_df = self.analytics.get_item_popularity(
                start_date=start_date,
                end_date=end_date,
                metric=metric_key,
                ranking=ranking_key,
                top_k=self.default_top_k,
                item_keyword=pop_keyword_val,
            )
            fig = self.visualisation.plot_interactive_item_bar(
                df=pop_df,
                x_col=metric_key,
                title=f"{ranking_choice} Items by {metric_choice}",
                x_label=metric_choice,
            )
            chart_event = st.plotly_chart(
                fig,
                use_container_width=True,
                on_select="rerun",
                selection_mode="points",
                key=f"ia_popularity_chart_{st.session_state['ia_chart_nonce']}",
            )

            selected_points = []
            if hasattr(chart_event, "selection") and chart_event.selection is not None:
                selected_points = chart_event.selection.get("points", [])
            elif isinstance(chart_event, dict):
                selected_points = chart_event.get("selection", {}).get("points", [])

            if selected_points:
                point = selected_points[0]
                clicked_item: str | None = None
                if "customdata" in point and point["customdata"] is not None:
                    raw_cd = point["customdata"]
                    clicked_item = str(raw_cd[0] if isinstance(raw_cd, list) else raw_cd).strip()
                elif "y" in point and point["y"] is not None:
                    clicked_item = str(point["y"]).strip()

                point_idx = point.get("point_index")
                current_sig = (point_idx, clicked_item)

                if clicked_item and current_sig != st.session_state["ia_last_bar_selection"]:
                    st.session_state["ia_last_bar_selection"] = current_sig
                    st.session_state["ia_repeat_keyword"] = clicked_item
                    st.rerun()
            else:
                st.session_state["ia_last_bar_selection"] = None
        except Exception as exc:
            self.logger.error(f"Item popularity error: {exc}")
            st.error(f"Failed to load item popularity: {exc}")

        # ---- Part 3: Item Repeat Purchases ----
        st.markdown("---")
        st.subheader("Item Repeat Purchases")

        if "ia_repeat_min_rate" not in st.session_state:
            st.session_state["ia_repeat_min_rate"] = 0.0
        if "ia_repeat_min_count" not in st.session_state:
            st.session_state["ia_repeat_min_count"] = 0

        def _clear_repeat_selection() -> None:
            st.session_state["ia_repeat_keyword"] = ""
            st.session_state["ia_last_bar_selection"] = None
            st.session_state["ia_chart_nonce"] += 1

        def _reset_repeat_filters() -> None:
            st.session_state["ia_repeat_keyword"] = ""
            st.session_state["ia_repeat_min_rate"] = 0.0
            st.session_state["ia_repeat_min_count"] = 0
            st.session_state["ia_last_bar_selection"] = None
            st.session_state["ia_chart_nonce"] += 1

        f1, f2, f3, f4, f5 = st.columns([1.6, 1.1, 1.1, 0.85, 0.75])
        with f1:
            repeat_keyword_val = st.text_input(
                "Item Keyword",
                key="ia_repeat_keyword",
                placeholder="All items (or click a bar above / type keyword)",
            )
        with f2:
            min_rate_val = st.number_input(
                "Minimum Repeat Purchase Rate (%)",
                min_value=0.0,
                max_value=100.0,
                step=1.0,
                key="ia_repeat_min_rate",
            )
        with f3:
            min_count_val = st.number_input(
                "Minimum Repeat Purchase Count",
                min_value=0,
                step=1,
                key="ia_repeat_min_count",
            )
        with f4:
            st.write("")
            st.write("")
            st.button(
                "Clear Selection",
                key="ia_clear_selection",
                use_container_width=True,
                on_click=_clear_repeat_selection,
            )
        with f5:
            st.write("")
            st.write("")
            st.button(
                "Reset",
                key="ia_repeat_reset",
                use_container_width=True,
                on_click=_reset_repeat_filters,
            )


        if repeat_keyword_val.strip():
            st.caption(f"Filtered to items matching keyword: `{repeat_keyword_val.strip()}`.")
        else:
            st.caption("Showing full repeat purchase ranking across all items in the selected date range.")

        try:
            rep_df = self.analytics.get_item_repeat_purchases(
                start_date=start_date,
                end_date=end_date,
                item_keyword=repeat_keyword_val,
                min_repeat_rate=float(min_rate_val),
                min_repeat_count=int(min_count_val),
            )
            display_df = rep_df[
                ["item_description", "repeat_purchase_rate", "repeat_purchase_count"]
            ].copy()

            # Sortable table via Streamlit column header click; paginated view below
            page_df, _, _ = self._paginate_dataframe(display_df, key_prefix="ia_repeat_table")
            st.dataframe(
                page_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "item_description": st.column_config.TextColumn("Item Description"),
                    "repeat_purchase_rate": st.column_config.NumberColumn(
                        "Repeat Purchase Rate (%)",
                        format="%.2f",
                    ),
                    "repeat_purchase_count": st.column_config.NumberColumn(
                        "Repeat Purchase Count",
                        format="%d",
                    ),
                },
            )
            st.download_button(
                label="Export CSV",
                data=self.exporter.to_csv_bytes(display_df),
                file_name="item_repeat_purchases.csv",
                mime="text/csv",
            )
        except Exception as exc:
            self.logger.error(f"Item repeat purchases error: {exc}")
            st.error(f"Failed to load repeat purchase metrics: {exc}")


    # ------------------------------------------------------------------
    # 7. Basket Analytics (Merged: Basket Activity Trends + Basket Size Distribution)
    # ------------------------------------------------------------------
    def show_basket_analytics(self) -> None:
        """Render shared date filter, interactive Basket Activity Trends, and discrete Basket Size Distribution."""
        st.header("Basket Analytics")
        st.caption("Explore shopping basket activity over time and basket size distribution.")

        # ---- Part 1: Shared Date Filter ----
        start_date, end_date = self._render_date_range_filter(
            key_prefix="ba_shared",
            default_all_time=True,
        )

        # ---- Part 2: Basket Activity Trends ----
        st.markdown("---")
        st.subheader("Basket Activity Trends")

        t_col1, t_col2 = st.columns([3, 1])
        with t_col1:
            granularity_choice = st.radio(
                "Time Granularity",
                options=["Monthly", "Daily"],
                index=0,
                horizontal=True,
                key="ba_trends_granularity",
            )
        gran_key = "monthly" if granularity_choice == "Monthly" else "daily"

        try:
            trends_df = self.analytics.get_basket_activity_trends(
                granularity=gran_key,
                start_date=start_date,
                end_date=end_date,
            )
            with t_col2:
                st.write("")
                st.download_button(
                    label="Export CSV",
                    data=self.exporter.to_csv_bytes(trends_df),
                    file_name=f"basket_activity_{gran_key}.csv",
                    mime="text/csv",
                    key="ba_export_trends",
                    use_container_width=True,
                )

            trends_fig = self.visualisation.plot_interactive_basket_trends(
                df=trends_df,
                granularity=gran_key,
            )
            st.plotly_chart(
                trends_fig,
                use_container_width=True,
                key="ba_trends_chart",
            )
        except Exception as exc:
            self.logger.error(f"Basket activity trends error: {exc}")
            st.error(f"Failed to load basket activity trends: {exc}")

        # ---- Part 3: Basket Size Distribution ----
        st.markdown("---")
        st.subheader("Basket Size Distribution")

        d_col1, d_col2 = st.columns([3, 1])
        with d_col1:
            threshold_val = int(
                st.number_input(
                    "Basket Size Threshold (Group sizes >= threshold into one bucket)",
                    min_value=2,
                    max_value=50,
                    step=1,
                    value=6,
                    key="ba_size_threshold",
                )
            )

        try:
            dist_df = self.analytics.get_basket_size_distribution(
                start_date=start_date,
                end_date=end_date,
                bucket_threshold=threshold_val,
            )
            with d_col2:
                st.write("")
                st.download_button(
                    label="Export CSV",
                    data=self.exporter.to_csv_bytes(dist_df),
                    file_name="basket_size_distribution.csv",
                    mime="text/csv",
                    key="ba_export_dist",
                    use_container_width=True,
                )

            dist_fig = self.visualisation.plot_interactive_basket_size_dist(
                df=dist_df,
            )
            st.plotly_chart(
                dist_fig,
                use_container_width=True,
                key="ba_size_dist_chart",
            )
        except Exception as exc:
            self.logger.error(f"Basket size distribution error: {exc}")
            st.error(f"Failed to load basket size distribution: {exc}")
            
    # ------------------------------------------------------------------
    # 8. Item Associations
    # ------------------------------------------------------------------
    def show_item_associations(self) -> None:
        """Render shared date filter, row-linked Common Item Combinations, and Frequently Bought Together."""
        st.header("Item Associations")
        st.caption(
            "Discover common item pairs across baskets and inspect items frequently bought together."
        )

        start_date, end_date = self._render_date_range_filter(
            key_prefix="ia",
            default_all_time=True,
        )

        try:
            available_items = self.algorithm_service.get_available_items(
                start_date=start_date,
                end_date=end_date,
            )
        except Exception as exc:
            self.logger.error(f"Item associations graph build error: {exc}")
            st.error(f"Failed to build item co-occurrence graph: {exc}")
            return

        if not available_items:
            st.info("No item co-occurrence data available for the selected date range.")
            return

        if "selected_assoc_item" not in st.session_state or st.session_state["selected_assoc_item"] not in available_items:
            st.session_state["selected_assoc_item"] = available_items[0]
        if "ia_target_item" not in st.session_state or st.session_state["ia_target_item"] not in available_items:
            st.session_state["ia_target_item"] = st.session_state["selected_assoc_item"]
        if "ia_last_row_idx" not in st.session_state:
            st.session_state["ia_last_row_idx"] = None
        if "ia_active_side" not in st.session_state:
            st.session_state["ia_active_side"] = "A"

        st.markdown(
            """
            <style>
            .ia-v-divider {
                border-left: 1px solid #E5E7EB;
                height: 100%;
                min-height: 520px;
                margin: 0 auto;
                width: 1px;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

        left_col, div_col, right_col = st.columns([1, 0.04, 1])

        with left_col:
            l_hdr, l_exp = st.columns([1.85, 1])
            with l_hdr:
                st.subheader("Common Item Combinations")
            with l_exp:
                left_top_k = int(
                    st.selectbox(
                        "Top K Combinations",
                        options=[10, 20, 50],
                        index=[10, 20, 50].index(self.default_top_k)
                        if self.default_top_k in [10, 20, 50]
                        else 0,
                        key="ia_left_topk",
                    )
                )

            comb_df = self.algorithm_service.find_item_combinations(
                start_date=start_date,
                end_date=end_date,
                top_k=left_top_k,
            )

            with l_exp:
                st.download_button(
                    label="Export CSV",
                    data=self.exporter.to_csv_bytes(comb_df),
                    file_name="common_item_combinations.csv",
                    mime="text/csv",
                    key="ia_export_left",
                    use_container_width=True,
                )

            comb_event = st.dataframe(
                comb_df,
                use_container_width=True,
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                key="ia_comb_grid_selection",
                column_config={
                    "item_a": st.column_config.TextColumn("Item A"),
                    "item_b": st.column_config.TextColumn("Item B"),
                    "co_occurrence_count": st.column_config.NumberColumn(
                        "Co-occurrence Count",
                        format="%d",
                    ),
                },
            )

            selected_comb_rows = (
                comb_event.selection.rows
                if hasattr(comb_event, "selection") and comb_event.selection is not None
                else []
            )
            if not comb_df.empty:
                active_row_idx = (
                    int(selected_comb_rows[0])
                    if selected_comb_rows and 0 <= selected_comb_rows[0] < len(comb_df)
                    else 0
                )

                # When the selected row changes, default to Item A and sync Select Item
                if active_row_idx != st.session_state["ia_last_row_idx"]:
                    st.session_state["ia_last_row_idx"] = active_row_idx
                    st.session_state["ia_active_side"] = "A"
                    first_item_a = str(comb_df.iloc[active_row_idx]["item_a"])
                    if first_item_a in available_items:
                        st.session_state["ia_target_item"] = first_item_a
                        st.session_state["selected_assoc_item"] = first_item_a

                chosen_row = comb_df.iloc[active_row_idx]
                item_a_val = str(chosen_row["item_a"])
                item_b_val = str(chosen_row["item_b"])

                st.caption(f"Selected Combination: **{item_a_val}** ↔ **{item_b_val}**")

                b_col1, b_col2 = st.columns(2)
                with b_col1:
                    if st.button(
                        f"Analyse Item A ({item_a_val})",
                        key="ia_btn_a",
                        type="primary" if st.session_state["ia_active_side"] == "A" else "secondary",
                        use_container_width=True,
                    ):
                        st.session_state["ia_active_side"] = "A"
                        if item_a_val in available_items:
                            st.session_state["selected_assoc_item"] = item_a_val
                            st.session_state["ia_target_item"] = item_a_val
                            st.rerun()
                with b_col2:
                    if st.button(
                        f"Analyse Item B ({item_b_val})",
                        key="ia_btn_b",
                        type="primary" if st.session_state["ia_active_side"] == "B" else "secondary",
                        use_container_width=True,
                    ):
                        st.session_state["ia_active_side"] = "B"
                        if item_b_val in available_items:
                            st.session_state["selected_assoc_item"] = item_b_val
                            st.session_state["ia_target_item"] = item_b_val
                            st.rerun()

        with div_col:
            st.markdown('<div class="ia-v-divider"></div>', unsafe_allow_html=True)

        with right_col:
            selected_target = str(st.session_state["ia_target_item"])

            r_hdr, r_exp = st.columns([1.85, 1])
            with r_hdr:
                st.subheader("Frequently Bought Together")
            with r_exp:
                right_top_k = int(
                    st.selectbox(
                        "Top K Associated Items",
                        options=[10, 20, 50],
                        index=[10, 20, 50].index(self.default_top_k)
                        if self.default_top_k in [10, 20, 50]
                        else 0,
                        key="ia_right_topk",
                    )
                )

            rel_df = self.algorithm_service.get_frequently_bought_together(
                target_item=selected_target,
                start_date=start_date,
                end_date=end_date,
                top_k=right_top_k,
            )

            with r_exp:
                st.download_button(
                    label="Export CSV",
                    data=self.exporter.to_csv_bytes(rel_df),
                    file_name=f"frequently_bought_together_{selected_target.replace(' ', '_')}.csv",
                    mime="text/csv",
                    key="ia_export_right",
                    use_container_width=True,
                )

            st.selectbox(
                "Select Item",
                options=available_items,
                key="ia_target_item",
            )
            st.session_state["selected_assoc_item"] = str(st.session_state["ia_target_item"])

            st.dataframe(
                rel_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "associated_item": st.column_config.TextColumn("Associated Item"),
                    "co_occurrence_count": st.column_config.NumberColumn(
                        "Co-occurrence Count",
                        format="%d",
                    ),
                    "confidence_pct": st.column_config.NumberColumn(
                        "Confidence (%) ?",
                        format="%.2f%%",
                        help=self.CONFIDENCE_TOOLTIP,
                    ),
                },
            )


