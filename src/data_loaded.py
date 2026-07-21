# src/data_loaded.py
import os
import calendar
from datetime import date
import pyodbc
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

class DataLoader:
    def __init__(self):
        driver = os.getenv('SQL_DRIVER')
        server = os.getenv('SQL_SERVER')
        database = os.getenv('SQL_NAME')
        username = os.getenv('SQL_USERNAME')
        password = os.getenv('SQL_PASSWORD')
        self.conn_str = (
            f"DRIVER={driver};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"UID={username};"
            f"PWD={password};"
        )

    def get_connection(self):
        return pyodbc.connect(self.conn_str)

    @staticmethod
    def _normalise(df):
        """Shape the proc output into the columns the rest of the app expects.

        1. Surface the store ADDRESS as the "Store" identifier used everywhere
           downstream (grouping, filters, charts). The proc also returns the
           store name in a separate "Location" column, which is kept for display.
        2. Coerce the "Date" column to a sortable 'YYYY/MM/dd' string regardless
           of the format the proc emits it in, so the date filters/pickers work.
        """
        if df.empty:
            return df

        # address -> Store (the store identifier). The proc's column casing may
        # vary, so match case-insensitively.
        if "Store" not in df.columns:
            for col in df.columns:
                if col.strip().lower() == "address":
                    df = df.rename(columns={col: "Store"})
                    break

        if "Date" in df.columns:
            parsed = pd.to_datetime(df["Date"], errors="coerce")
            df["Date"] = parsed.dt.strftime("%Y/%m/%d").where(
                parsed.notna(), df["Date"].astype(str)
            )

        return df

    def fetch_store_dataframe(
        self,
        type_val=1,
        user_id=0,
        clid=9,
        fdate='2026-07-01',
        tdate='2026-07-30',
        region='',
        district='',
        location='',
        employee=''
    ):
        """
        Execute PY_AI_Store_OpenClose_Report and return the result as a
        pandas DataFrame. The proc returns one row per store/day with BOTH the
        opening and closing discipline side-by-side.

        The proc returns the store "Location" (company name) and its "address"
        separately. Per the reporting design the store is identified by its
        ADDRESS, so the address column is surfaced downstream as "Store".
        """
        sql = """
            SET NOCOUNT ON;
            EXEC [dbo].[PY_AI_Store_OpenClose_Report]
                @Type = ?,
                @User_Id = ?,
                @CLID = ?,
                @FDATE = ?,
                @TDATE = ?,
                @REGION = ?,
                @DISTRICT = ?,
                @LOCATION = ?,
                @EMPLOYEE = ?
        """
        with self.get_connection() as conn:
            # Safety net: fail with an error after 3 minutes instead of hanging
            # forever if the proc is given a pathological date range.
            conn.timeout = 180
            cursor = conn.cursor()
            cursor.execute(sql, (
                type_val, user_id, clid, fdate, tdate,
                region, district, location, employee
            ))
            # The proc may emit non-query result sets first; advance until we
            # reach one that actually returns rows.
            while True:
                if cursor.description is not None:
                    columns = [col[0] for col in cursor.description]
                    rows = cursor.fetchall()
                    if rows:
                        df = pd.DataFrame.from_records(
                            [tuple(r) for r in rows], columns=columns
                        )
                        return self._normalise(df)
                if not cursor.nextset():
                    break
            return pd.DataFrame()

    def get_latest_close_date(self):
        """Return the most recent date with ANY clock-out activity.

        Includes days that only have still-open stores (status 'Store Open'),
        so this tracks the latest date present in the DB. On such a day the
        report shows every active store as 'Did not close register'.
        """
        sql = """
            SELECT MAX(TRY_CONVERT(date, clockouttime))
            FROM Employee_Time_Attendace
            WHERE locationid IS NOT NULL
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql)
            row = cursor.fetchone()
            return row[0] if row else None

    def get_active_dates_between(self, start, end):
        """Return the sorted list of dates in [start, end] with ANY activity.

        Counts any clock-out (open or closed) so the proc is run for every day
        present in the DB, including in-progress days with no closings yet.
        """
        sql = """
            SELECT DISTINCT TRY_CONVERT(date, clockouttime) AS d
            FROM Employee_Time_Attendace
            WHERE locationid IS NOT NULL
              AND TRY_CONVERT(date, clockouttime) BETWEEN ? AND ?
            ORDER BY d
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (str(start), str(end)))
            return [r[0] for r in cursor.fetchall() if r[0] is not None]

    def get_active_dates(self, year, month):
        """Return the sorted list of dates in the given month that have data."""
        first = date(year, month, 1)
        last = date(year, month, calendar.monthrange(year, month)[1])
        return self.get_active_dates_between(first, last)

    def fetch_store_range(self, fdate, tdate, progress=False, **kwargs):
        """
        Fetch the Store Close Report for the date range [fdate, tdate] by calling
        the proc once per day that has data (the proc only reports on its @TDATE),
        then concatenating into a single DataFrame.

        progress=True prints a running count (useful for wide ranges).
        """
        dates = self.get_active_dates_between(fdate, tdate)
        frames = []
        for i, d in enumerate(dates, 1):
            day = d.isoformat()
            if progress and (i == 1 or i % 10 == 0 or i == len(dates)):
                print(f"  fetching day {i}/{len(dates)} ({day})...", flush=True)
            df = self.fetch_store_dataframe(fdate=day, tdate=day, **kwargs)
            if not df.empty:
                frames.append(df)
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    def fetch_store_month(self, year=None, month=None, **kwargs):
        """
        Fetch the whole Store Close Report for a month by calling the proc once
        per day that has data (the proc only reports on its @TDATE), then
        concatenating into a single DataFrame.

        If year/month are omitted, the most recent month with data is used.
        """
        if year is None or month is None:
            latest = self.get_latest_close_date()
            if latest is None:
                return pd.DataFrame()
            year, month = latest.year, latest.month

        frames = []
        for d in self.get_active_dates(year, month):
            day = d.isoformat()
            df = self.fetch_store_dataframe(fdate=day, tdate=day, **kwargs)
            if not df.empty:
                frames.append(df)

        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)
