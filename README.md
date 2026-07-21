# Store Open/Close Report

An interactive reporting tool for store **opening and closing discipline**. It
pulls time-and-attendance data from SQL Server via the
`PY_AI_Store_OpenClose_Report` stored procedure, generates an AI management
briefing with Azure OpenAI, and produces a self-contained, offline HTML
dashboard with live filters, charts, and an Excel export.

---

## Table of contents

- [What it does](#what-it-does)
- [Project structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Setup](#setup)
- [Configuration (`.env`)](#configuration-env)
- [Usage](#usage)
- [How it works](#how-it-works)
- [The dashboard UI](#the-dashboard-ui)
- [Stored procedure behaviour & limitations](#stored-procedure-behaviour--limitations)
- [Troubleshooting](#troubleshooting)

---

## What it does

For each store/day, the proc returns the **opening** and the **closing** side by
side, and classifies each.

**Opening** (`Store Open Time Variance`):

| Outcome | Meaning |
|---|---|
| **OnTime** | Opened exactly at scheduled time |
| **Open** | Opened at/before scheduled time (acceptable) |
| **Opened Late** | Opened after scheduled time |
| **Did not open register** | Store never opened that day |

**Closing** (`Store Close Time Variance`):

| Outcome | Meaning |
|---|---|
| **OnTime** | Closed exactly at scheduled time |
| **Closed** | Closed at/after scheduled time (acceptable) |
| **Closed Early** | Closed before scheduled time (lost trading hours) |
| **AutoPunchout** | System-forced close (`11:59PM`, >12h, or 0h) — employee never closed properly |
| **Did not close register** | Store never opened a closing session that day |

From this it produces:

- **KPI tiles** — store/day records, **open compliance %**, **close compliance %**,
  did-not-open, did-not-close, auto punch-outs, stores, employees.
- **Charts** — opening-outcome distribution, closing-outcome distribution, worst
  stores (non-compliant opens *or* closes), and daily opening/closing mix.
- **AI insights** — a management briefing (opening & closing compliance, stores to
  watch, people of concern, revenue & risk, trends, recommended actions) generated
  by Azure OpenAI.
- **Data table** — every row, filterable and exportable to Excel (CSV).

> **Store vs. Location.** The proc returns two identifiers per row: the store
> **address** and the store **Location** (company/branch name). The app uses the
> **address** as the "Store" identifier shown in the table and charts, and uses
> **Location** as the value for the **Location filter** dropdown. The `Location`
> column itself is not shown in the table (it drives the filter only).

---

## Project structure

```
store-close-report/
├── dashboard.py            # Main deliverable: builds the interactive HTML dashboard
├── main.py                 # Console version: prints the table + AI insights to the terminal
├── requirements.txt
├── .env                    # Secrets & connection settings (not committed)
├── t1.sql                  # The current proc: PY_AI_Store_OpenClose_Report (open + close)
├── sql/
│   └── PY_AI_Store_Close_Report.sql   # Earlier close-only proc (superseded)
├── store_close_dashboard-<YYYY-MM-DD>.html   # Generated output (created by dashboard.py)
└── src/
    ├── data_loaded.py      # DataLoader: SQL Server connection + proc calls + normalisation
    └── ai_insights.py      # AIInsights: Azure OpenAI briefing generation
```

---

## Prerequisites

- **Python 3.11+**
- **Microsoft ODBC Driver for SQL Server** (e.g. "ODBC Driver 17/18 for SQL Server") installed on the machine — required by `pyodbc`.
- Network access to the SQL Server instance.
- The `PY_AI_Store_OpenClose_Report` proc deployed to the target database
  (run `t1.sql`, which is an `ALTER PROC`, on `BI_Wireless_9`).
- An **Azure OpenAI** deployment (key, endpoint, deployment name).

---

## Setup

```bash
# from the project root
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt   # Windows
# (or: source .venv/bin/activate && pip install -r requirements.txt)
```

Then create the `.env` file (see below), and deploy `t1.sql` to the database.

---

## Configuration (`.env`)

Create a `.env` file in the project root with these keys:

```ini
# SQL Server
SQL_DRIVER=ODBC Driver 17 for SQL Server
SQL_SERVER=your-server-host
SQL_NAME=your-database-name
SQL_USERNAME=your-username
SQL_PASSWORD=your-password

# Azure OpenAI
AZURE_OPENAI_KEY=your-key
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/openai/v1/
AZURE_OPENAI_DEPLOYMENT=your-deployment-name
```

Notes:
- `AZURE_OPENAI_ENDPOINT` uses the newer **`/openai/v1/`** surface. The client is
  created with `AsyncOpenAI(base_url=AZURE_OPENAI_ENDPOINT, api_key=AZURE_OPENAI_KEY)`
  (see `src/ai_insights.py`) — do **not** use the classic `AzureOpenAI(azure_endpoint=…, api_version=…)`
  class with this endpoint (it returns 404).
- `.env` holds credentials — keep it out of source control.

---

## Usage

### Interactive dashboard (recommended)

```bash
.venv/Scripts/python.exe dashboard.py
```

- Loads **all** available data from the database, generates AI insights for the
  **latest month**, writes `store_close_dashboard-<YYYY-MM-DD>.html`, and opens it
  in your browser.
- Progress prints one line per ~10 days fetched (the proc is single-day; see below).

Flags:

| Flag | Description |
|---|---|
| `--output PATH` | Write the HTML somewhere other than the default dated filename |
| `--no-open` | Don't auto-open the browser after generating |

The dashboard is a single self-contained HTML file — no server, works offline,
can be emailed or shared.

### Console report

```bash
.venv/Scripts/python.exe main.py
```

Prints the latest month's table, numeric opening **and** closing outcome
breakdowns, and the AI insights to the terminal.

---

## How it works

```
SQL Server (PY_AI_Store_OpenClose_Report)
        │  one call per active day (proc is single-day)
        ▼
src/data_loaded.py  ──►  pandas DataFrame (all rows, normalised)
        │
        ├──►  src/ai_insights.py  ──►  Azure OpenAI  ──►  markdown briefing
        │
        ▼
dashboard.py  ──►  embeds rows as JSON + renders HTML/CSS/JS  ──►  store_close_dashboard-<date>.html
```

1. **`DataLoader`** (`src/data_loaded.py`)
   - Connects to SQL Server with `pyodbc` using the `.env` settings.
   - `get_latest_close_date()` — the most recent date with any clock-out activity.
   - `get_active_dates_between(start, end)` — every date in the range that has activity.
   - `fetch_store_dataframe(...)` — runs the proc for a single `TDATE`, returns a DataFrame
     (uses `SET NOCOUNT ON` and skips non-query result sets).
   - `fetch_store_range(fdate, tdate)` / `fetch_store_month(year, month)` — loop the proc
     per active day and concatenate.
   - `_normalise(df)` — surfaces the store **address** as the `Store` identifier and
     coerces the `Date` column to a sortable `YYYY/MM/dd` string, whatever format the
     proc emits.

2. **`AIInsights`** (`src/ai_insights.py`)
   - Sends a system prompt + a data summary + a task prompt to Azure OpenAI.
   - Returns a markdown briefing with six fixed H2 sections (opening & closing).
   - Parses `Total Hrs` (`"H:MM"`) into decimal hours for the hours summary.
   - The `'-'` employee placeholder (did-not-open / did-not-close rows) is excluded
     from people analysis.

3. **`dashboard.py`**
   - Fetches all data, scopes AI insights to the latest month, embeds the rows as JSON,
     and renders a fully client-side dashboard (filtering/charts/table recompute in the browser).

---

## The dashboard UI

- **Tabs:** **AI Insights** (default) · Overview · Data.
- **Filters (client-side):**
  - **Date range** — a single custom range picker; click a start day, then an end day
    (single click = that day). Bounded to the loaded data range.
  - **Location** — dropdown of all store Locations (names) from the database.
  - **Preset chips** — Recent Date (default), This week, This month, Last month,
    Last 7 days, Last 30 days, All.
  - **Reset** — back to the latest date.
- **Overview** — KPI tiles + opening-outcome bars + closing-outcome bars + worst-stores
  bars + daily opening/closing mix (daily charts appear when the range spans multiple days).
- **AI Insights** — six colour-coded section cards (fixed for the latest month; they do
  not change with the filters, since the browser can't call the API).
- **Data** — full table with an **Export to Excel** button (downloads the currently
  filtered rows as a UTF-8 CSV that opens in Excel). The `Location` column is not shown
  in the table — it drives the Location filter instead.
- **Theme** — light by default, with a 🌙/☀ toggle (remembered via `localStorage`).

---

## Stored procedure behaviour & limitations

`PY_AI_Store_OpenClose_Report` (defined in `t1.sql`) is **single-day by design**:

- It filters opens on `TRY_CONVERT(date, clockintime) = @TDATE` and closes on
  `TRY_CONVERT(date, clockouttime) = @TDATE`, and **ignores** `@FDATE` and the
  `@REGION / @DISTRICT / @LOCATION / @EMPLOYEE / @Type` parameters entirely.
- The output `Date` column is stamped to `@TDATE`.
- It uses **local** temp tables (`#OPR_Policy`, `#storeopen`, …) so repeated per-day
  calls don't collide.

Consequences:

- **Multi-day / full-history views require one proc call per day.** Loading all data
  takes roughly **1–2 minutes** each time `dashboard.py` runs.
- **Region / District cannot be filtered** — those columns aren't in the result set.
  Location, Date, and Outcome filtering are done in the browser on the loaded data.
- The **latest date may show 100% "Did not open/close register"** if it's an in-progress
  day where stores are still open (no closings recorded yet). This is accurate, not a bug.
- Attendance is read only from the local database's `Employee_Time_Attendace`. The max
  reported date reflects the latest data **loaded into that table** — if it lags the
  calendar date, that's an upstream ETL/sync gap, not a report bug.
- The generated HTML embeds all rows. Selecting **All** renders the whole table inline
  (long page). Typical views (a day/month) are small.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `pyodbc.InterfaceError: Data source name not found` | Install the Microsoft ODBC Driver and match `SQL_DRIVER` to its exact name. |
| `There is already an object named '##…'` | You're running an old proc build with **global** temp tables. Redeploy `t1.sql` (it uses local `#` temp tables). |
| `Previous SQL was not a query` | The proc emits row-count messages; `data_loaded.py` already sends `SET NOCOUNT ON` — ensure you're on the current code. |
| Azure OpenAI `404 Resource not found` | Use the `/openai/v1/` endpoint with `AsyncOpenAI(base_url=…)`, not the classic `AzureOpenAI` client. |
| Max date is older than expected | The source `Employee_Time_Attendace` table hasn't been loaded past that date yet — check the upstream ETL/sync, and confirm `.env` points at the right server/DB. |
| Dashboard shows stale data / old layout | Hard-refresh the browser (Ctrl+F5) — `file://` pages can cache. |
| Generation is slow | Expected — one proc call per active day. |
