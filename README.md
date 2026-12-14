# Supermarket Basket Data Management and AI-Ready Analytics System

A modular Python and Streamlit application for supermarket basket data management, exploratory analysis, and item association discovery, developed for **WM9QF**.

**Repository:** https://github.com/freequiet/supermarket_basket_system  
**Quick launch:** `streamlit run main.py`

## 1. Project Overview & Key Features

The application supports importing and cleaning supermarket purchase records, managing data in SQLite, and exploring purchasing behaviour through interactive Plotly charts and a custom item co-occurrence graph.

### Core functional modules

- **Overview**
  - **Dashboard:** View full-history totals for members, baskets, purchase records, and distinct items, together with a monthly basket activity trend.
- **Data Management**
  - **Import Data:** Validate CSV columns and records, preview cleaned data and validation statistics, and confirm before importing. SHA-256 file-content hashes prevent re-importing an identical file.
  - **Purchase Records Management:** Create individual purchase records; filter and browse records; update item descriptions; delete individual records with confirmation; and export matching records to CSV. Default order: purchase date ASC, member ID ASC, record ID ASC.
  - **Basket Search:** Search baskets by basket ID, member ID, dates, item keyword, and basket size; inspect grouped item counts; and delete entire baskets with confirmation.
- **Data Analytics**
  - **Member Analytics:** Explore top active members using an interactive Plotly chart; select a member to view full purchase history, summary metrics, and exportable results.
  - **Item Analytics:** Explore top/bottom items by basket frequency or item-record frequency. Select a chart item to inspect repeat-purchase results; use date, keyword, rate, and count filters.
  - **Basket Analytics:** View monthly or daily basket activity trends and a basket size distribution with a configurable grouping threshold. Both analyses share a date range and offer CSV exports.
  - **Item Associations:** Explore common item pairs and items frequently bought together. Select a combination row, then choose **Analyse Item A** or **Analyse Item B** to inspect the selected item's associated products, co-occurrence counts, and directional confidence. Each area has its own Top K control and CSV export.

## 2. System Architecture

The application uses a **modular, layered design** with separation of responsibilities across user interaction, data preparation, persistence, analytics, algorithms, visualisation, exporting, and logging. `main.py` initializes the services and passes them to the Streamlit interface.

```text
supermarket_basket_system/
├── main.py                       # Application entry point and service initialization
├── config.json                   # Application configuration
├── requirements.txt              # Python dependencies
├── pyproject.toml                # pytest and coverage configuration
├── .streamlit/
│   └── config.toml               # Streamlit configuration
├── ui/
│   └── user_interface.py         # Pages, user actions, and session state
├── analytics/
│   ├── basket_analytics.py       # SQL-backed metrics and analytical queries
│   └── algorithm_service.py      # Weighted co-occurrence graph and lazy rebuild
├── services/
│   ├── visualisation_service.py  # Plotly visualisations
│   ├── report_exporter.py        # CSV exports
│   └── activity_logger.py        # Activity and error logging
├── data/
│   ├── config_loader.py          # Configuration loading
│   ├── data_loader.py            # CSV loading and file hashing
│   └── data_cleaner.py           # Validation and normalization
├── database/
│   ├── database_manager.py       # SQLite connections and schema
│   └── basket_repository.py      # CRUD operations and queries
├── test/                         # Automated tests
├── samples/                      # Sample resources
├── db/                           # Local database storage
└── logs/                         # Runtime logs
```

Generated files and directories such as `__pycache__/`, `.pytest_cache/`, `.coverage`, and `htmlcov/` are omitted from this overview.

### Architectural highlights

- **Separation of concerns:** UI actions use repository and analytics services rather than embedding SQL queries or graph-building logic in page code.
- **Graph cache invalidation:** Successful data-changing operations mark the association graph as dirty; the graph is rebuilt on demand.
- **Consistent visual design:** Streamlit controls and Plotly charts use a coordinated purple theme.

## 3. Core Business Rules & Algorithms

### Basket and purchase-record semantics

- **Basket grouping:** Records with the same `Member_number` and `Date` belong to one logical basket.
- **Repeated line items:** Multiple records for the same item in one basket are retained. They contribute to purchase-record counts and basket size.
- **Dates:** Dates use the consistent `DD/MM/YYYY` (`%d/%m/%Y`) format throughout the application, including date input and display.
- **Duplicate imports:** SHA-256 identifies files with **identical content**. It does not guarantee detection of overlapping records across different files. Legitimate repeated item rows are preserved.

### Repeat purchase analysis

Repeat purchases are measured using **purchase records, not distinct baskets**. Within the selected date range, a member is a repeat buyer of an item when that member has **at least two purchase records** for that item. Records repeated within the **same basket also count**.

For each item:

- **Total Buyers:** Number of distinct members with at least one record for the item.
- **Repeat Buyers:** Number of distinct members with at least two records for the item.
- **Repeat Purchase Rate (%):** `(Repeat Buyers / Total Buyers) × 100`.
- **Repeat Purchase Count:** Sum of `max(purchase records for each member-item pair − 1, 0)` across members.

**Example:** If a member has three records for `whole milk`, that member contributes **one repeat buyer** and **two repeat purchases**, whether the records are in one basket or multiple baskets. A member with only one record is a buyer but not a repeat buyer.

These metrics are recalculated within the selected date range. They describe repeated recorded purchases and do not necessarily indicate separate shopping visits.

### Graph-based item associations

The custom `ItemCooccurrenceGraph` represents distinct items as vertices in an **undirected, weighted graph**. An edge between items A and B has a weight equal to the number of distinct baskets containing both items.

- **In-basket deduplication:** The graph uses a set of items from each basket before generating pairs. A basket containing `whole milk`, `whole milk`, and `other vegetables` contributes **one** co-occurrence to that pair, not two.
- **No self-pairs:** An item is not paired with itself.
- **Directional confidence:** For a selected item A and associated item B:

  `Confidence(A → B) = Count(baskets containing both A and B) / Count(baskets containing A) × 100%`

  For example, if 222 baskets contain both items and 2,362 baskets contain A, confidence is approximately **9.40%**. The co-occurrence count is symmetric, but `Confidence(A → B)` may differ from `Confidence(B → A)` because their denominators differ.
- **Lazy rebuilding and dirty flag:** The graph is cached for the active date range. Data changes mark it dirty; a later association query rebuilds it when necessary. Changing the date range also requires a rebuild.

Confidence indicates how often an associated item appears among baskets containing the selected item. It should not be interpreted on its own as proof of a strong causal or predictive relationship.

## 4. Dataset Specification

Import a CSV file containing the following required columns (additional columns are not needed for this analysis):

| Column | Expected content | Example |
|---|---|---|
| `Member_number` | Valid positive integer member identifier | `1808` |
| `Date` | Date in `DD/MM/YYYY` format | `21/07/2015` |
| `itemDescription` | Non-empty product name | `whole milk` |

### Cleaning and validation

1. Verify that the required columns are present.
2. Validate member identifiers, dates, and item descriptions; remove invalid or missing records.
3. Normalize item names and validate/standardize dates using `DD/MM/YYYY` (`%d/%m/%Y`).
4. Show a preview and summary of valid, removed, and repeated rows, as well as member and basket counts.
5. Import only after the user confirms the cleaned data.

Repeated item rows are **reported but retained** because they can represent multiple purchase records. Importing the exact same file content again is blocked using its SHA-256 hash.

## 5. Installation & Quick Start

### Prerequisites

- Python **3.10+**
- `pip`

### Clone the repository

```bash
git clone https://github.com/freequiet/supermarket_basket_system.git
cd supermarket_basket_system
```

### Create and activate a virtual environment (recommended)

**Windows PowerShell:**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Run the application

```bash
streamlit run main.py
```

Open the local address shown in the terminal (typically `http://localhost:8501`). The application uses `config.json` for settings such as the database path, log path, and date format. Database tables are initialized at startup.

## 6. User Guide

The sidebar organizes the application into **Overview**, **Data Management**, and **Data Analytics**. A typical workflow is to import data, inspect or maintain records, then explore the analytical pages.

**Date range filters:** To choose a custom **Start Date** and/or **End Date**, first **uncheck All Time**. While **All Time** is selected, the full available date range is used. Dates are shown in `DD/MM/YYYY` format.

### 6.1 Dashboard

Open **Dashboard** to review overall member, basket, record, and distinct-item totals and the monthly basket activity trend. These summary metrics cover the stored dataset.

### 6.2 Import Data

1. Open **Import Data** and upload a CSV containing `Member_number`, `Date`, and `itemDescription`.
2. Review the cleaning summary, including removed invalid rows and detected duplicate rows, and inspect the cleaned-data preview.
3. Select **Confirm & Import** to write the validated records to SQLite, or cancel to avoid importing.
4. If the same file content was already imported, the SHA-256 check prevents a second import.

Repeated item records within a basket are retained rather than automatically discarded.

### 6.3 Purchase Records Management

- Use **Create Purchase Record** to enter a member ID, purchase date, and item description.
- Filter records by member ID, item keyword, date range, and minimum/maximum basket size. For a custom date range, uncheck **All Time** first.
- Browse paginated results in the default order **Purchase Date ASC → Member ID ASC → Record ID ASC**.
- Select a table row or a record ID to inspect it, update its **item description**, or delete that individual record after confirmation.
- Use **Export CSV (All Matching)** to download the filtered results, not just the visible page.

Changes to purchase records can affect basket sizes and analytical results.

### 6.4 Basket Search

- Search by exact basket ID or member ID, date range, item keyword, and basket size bounds. For a custom date range, uncheck **All Time** first.
- Select a result row to inspect its basket details. The item list groups matching names and shows an **Item Count**; this is distinct from the basket's total number of purchase records.
- Use the deletion confirmation control before deleting an **entire basket and its associated purchase records**.
- Export matching basket results to CSV.

### 6.5 Member Analytics

1. To set a custom date range, uncheck **All Time**, then choose **Start Date** and **End Date**. Review the **Most Active Members** ranking. Adjust the Top N setting if needed.
2. Select a member from the interactive Plotly chart or enter a member ID directly.
3. Inspect the member's **complete purchase history**, including total baskets, total item records, and first/last purchase dates.
4. Export the available history results when needed.

The ranking's date filter applies to the ranking; the member history provides the selected member's full recorded history.

### 6.6 Item Analytics

1. To set a custom shared date range for both item analyses, uncheck **All Time** before choosing **Start Date** and **End Date**.
2. In **Item Popularity**, choose Top/Bottom ranking and **Basket Frequency** or **Item Record Frequency**. Optionally filter item names.
3. Select a bar to explore repeat-purchase information for that item.
4. In **Item Repeat Purchases**, refine the results using an item keyword, minimum repeat purchase rate, or minimum repeat purchase count. Clear the selection or reset filters as needed.
5. Sort the repeat-purchase table and export the results to CSV.

**Basket Frequency** counts distinct baskets containing an item; **Item Record Frequency** counts purchase-record rows. Repeat-purchase metrics follow the record-based definition in Section 3.

### 6.7 Basket Analytics

- To select a custom period for both charts, uncheck **All Time** first, then set **Start Date** and **End Date**.
- In **Basket Activity Trends**, switch between **Monthly** and **Daily** views. Use the interactive chart to inspect or zoom into the trend.
- In **Basket Size Distribution**, change the **Basket Size Threshold** to group sizes at or above that value into a final category (for example, `6+`).
- Export each analysis separately as CSV.

Basket size represents the number of purchase-record rows in a basket, including repeated item records. A size of one should appear when such baskets exist in the selected data.

### 6.8 Item Associations

1. To select a custom shared date range, uncheck **All Time** first, then set **Start Date** and **End Date**.
2. In **Common Item Combinations**, choose **Top K Combinations** and select one row in the table.
3. Click **Analyse Item A** or **Analyse Item B** to use that item as the target in **Frequently Bought Together**.
4. Alternatively, choose a target item directly from **Select Item** on the right.
5. Adjust **Top K Associated Items** and inspect co-occurrence counts and **Confidence (%)**. The question-mark help explains confidence.
6. Export combinations and associated-item results using their respective CSV buttons.

A high co-occurrence count means the pair appears together in many baskets. Confidence answers a different, directional question: among baskets containing the selected item, what percentage also contain the associated item?

## 7. Running Tests

Automated tests are kept in the `test/` directory. The suite includes tests for loading and cleaning, repository CRUD, analytics and co-occurrence logic, and visualisation-related behaviour.

**Run the test suite:**

```bash
pytest
```

**Run tests with terminal coverage details:**

```bash
pytest --cov --cov-report=term-missing
```

**Generate both terminal and HTML coverage reports:**

```bash
pytest --cov --cov-report=term-missing --cov-report=html
```

Open `htmlcov/index.html` to view the generated HTML report. Coverage results reflect the tests actually collected and executed; they should not be interpreted as proof that every possible scenario has been tested.

> **Configuration note:** The provided `pyproject.toml` currently specifies `testpaths = ["tests"]`, while the project directory is named `test/`. Update that setting to `testpaths = ["test"]` for consistent default test discovery.
