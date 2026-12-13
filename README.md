# supermarket_basket_system

A modular Python and Streamlit application for supermarket basket data management, exploratory data analysis, and association pattern discovery (developed for WM9QF-15).

**Repository:** [https://github.com/freequiet/supermarket_basket_system](https://github.com/freequiet/supermarket_basket_system)  
**Quick Launch:** `streamlit run main.py`

---

## 1. Project Overview & Key Features

`supermarket_basket_system` provides an end-to-end workflow for ingesting raw supermarket transaction logs, maintaining data integrity in SQLite, and exploring customer purchasing patterns through interactive Plotly visualisations and graph-based association analytics.

### Core Functional Modules
* **Overview (`Dashboard`)**
  * Displays full-history summary metrics (total members, baskets, purchase records, and distinct items) alongside a monthly basket activity trend chart.
* **Data Management**
  * **Import Data:** Validates uploaded CSV files, computes SHA-256 content hashes to block duplicate file imports, previews cleaned rows, and navigates directly to record management upon successful ingestion.
  * **Purchase Records Management:** Supports filtered browsing (sorted deterministically by `purchase_date ASC, record_id ASC`), row-level item updates with validation, and safe single-record or whole-basket deletion with explicit confirmation summaries.
  * **Basket Search:** Enables multi-criteria lookup across members, date ranges, item keywords, and basket size bounds.
* **Data Analytics**
  * **Member Analytics:** Interactive Plotly bar chart of top active members linked via click selection to inspect each member's complete purchase history.
  * **Item Analytics:** Shared date filtering across an interactive Plotly item popularity bar chart (`Basket Frequency` vs. `Item Record Frequency`) linked directly to a sortable repeat-purchase table and CSV export.
  * **Basket Analytics:** Interactive Plotly time-series trends (`Monthly` / `Daily` granularity with zoom support) and discrete-category basket size distribution (`2`, `3`, `4`, `5`, `6+`) with percentage tooltips.
  * **Item Associations:** Side-by-side exploration of top co-occurring item pairs and item-specific association rules (`Co-occurrence Count` and `Confidence (%)`), featuring row-selection cross-filtering (`Analyse Item A` / `Analyse Item B`) and CSV export.

---

## 2. System Architecture

The codebase follows a strict layered architecture to separate presentation, analytical logic, infrastructure services, data ingestion, and persistence:

```text
supermarket_basket_system/
├── main.py                     # Application entry point and dependency wiring
├── ui/
│   └── user_interface.py       # Streamlit pages, session state coordination, and Warwick purple (#5B2C6F) theme
├── analytics/
│   ├── basket_analytics.py     # SQL-backed KPIs, member/item metrics, repeat rates, and basket distributions
│   └── algorithm_service.py    # Custom ItemCooccurrenceGraph and lazy-rebuilding AlgorithmService
├── services/
│   ├── visualisation_service.py# Interactive Plotly chart builders
│   ├── report_exporter.py      # UTF-8 CSV byte-stream export utilities
│   └── activity_logger.py      # Structured audit logging for imports, updates, deletions, and errors
├── data/
│   ├── config_loader.py        # Application configuration loader
│   ├── data_loader.py          # Raw CSV reading and file-hash calculation
│   └── data_cleaner.py         # Date parsing (DD/MM/YYYY), normalization, and row validation
├── database/
│   ├── database_manager.py     # SQLite connection lifecycle and schema initialization
│   └── basket_repository.py    # Parameterized CRUD queries, duplicate import checks, and basket aggregation
└── test/                       # Pytest unit and integration test suite
```

### Architectural Highlights
* **Separation of Concerns:** UI components in `ui/` never execute raw SQL or graph mutations directly; all data mutations route through `BasketRepository` and trigger `AlgorithmService.mark_dirty(...)`.
* **Consistent Visual Identity:** Styled with a custom University of Warwick purple palette (`#5B2C6F`) across navigation controls, interactive charts, and action highlights.

---

## 3. Core Business Rules & Algorithms

### Basket & Record Semantics
* **Basket Grouping Rule:** Purchase records sharing the same `Member_number` and `Date` map to a single logical shopping basket (`baskets` table).
* **Duplicate Line Items:** Duplicate item entries within the same basket are preserved in `purchase_records` so total item volume remains accurate, while basket-level item sets are deduplicated during co-occurrence modelling to prevent artificial inflation.
* **Date Normalization:** Raw CSV dates formatted as `DD/MM/YYYY` are validated and converted to ISO-8601 (`YYYY-MM-DD`) in SQLite for reliable chronological sorting and range filtering.

### Graph-Based Association Algorithm (`ItemCooccurrenceGraph`)
* **Undirected Weighted Graph:** Each distinct item is represented as a vertex, and an undirected weighted edge `(u, v)` stores the number of distinct baskets containing both `u` and `v`.
* **In-Basket Deduplication:** Before generating pairwise combinations via `itertools.combinations`, items within each basket are deduplicated (`set`). For example, a basket containing `["whole milk", "whole milk", "other vegetables"]` contributes **1** co-occurrence to `(other vegetables, whole milk)` rather than 2.
* **Confidence Metric:** For a target item $A$ and an associated item $B$, directional confidence is computed as:
  $$\text{Confidence}(A \rightarrow B) = \frac{\text{Baskets containing both } A \text{ and } B}{\text{Baskets containing } A} \times 100\%$$
* **Lazy Rebuilding + Dirty Flag:** `AlgorithmService` caches the built graph for the active `(start_date, end_date)` window and only rebuilds when underlying records change (`dirty = True`) or the user selects a new date range.

---

## 4. Dataset Specification

The system expects transaction CSV files structured with the following three columns:

| Column Name | Type | Description | Example |
| :--- | :--- | :--- | :--- |
| `Member_number` | Integer / String | Unique customer identifier | `1808` |
| `Date` | String (`DD/MM/YYYY`) | Transaction date | `21/07/2015` |
| `itemDescription` | String | Product name (trimmed and normalized during cleaning) | `whole milk` |

### Data Cleaning & Validation Rules
* Rows with missing `Member_number`, invalid or unparseable `Date` strings, or blank `itemDescription` values are filtered out during ingestion and summarized in the import validation report.
* Re-importing an identical CSV file is prevented automatically using a stored SHA-256 file hash check.

---

## 5. Installation & Quick Start

### Prerequisites
* Python **3.10+**
* `pip` package manager

### Step-by-Step Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/freequiet/supermarket_basket_system.git
   cd supermarket_basket_system
   ```

2. **Create and activate a virtual environment (recommended):**
   * **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .venv\Scripts\Activate.ps1
     ```
   * **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the application:**
   ```bash
   streamlit run main.py
   ```
   Once started, open the local URL printed in the terminal (typically `http://localhost:8501`) in your browser.

---

## 6. Running Tests

The `test/` directory contains automated unit and integration tests covering data cleaning, SQLite repository operations, analytical queries, Plotly visualisation builders, CSV exports, and co-occurrence graph behaviour.

* **Run the standard test suite:**
  ```bash
  pytest
  ```

* **Run tests with line-by-line coverage reporting:**
  ```bash
  pytest --cov --cov-report=term-missing
  ```