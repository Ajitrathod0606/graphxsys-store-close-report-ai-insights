# main.py
import calendar

from tabulate import tabulate

from src.data_loaded import DataLoader
from src.ai_insights import generate_insights


def main():
    loader = DataLoader()

    # 1. Detect the most recent month that has data ("max month year")
    latest = loader.get_latest_close_date()
    if latest is None:
        print("No store-close data found.")
        return
    year, month = latest.year, latest.month
    print(f"Latest data: {latest}  ->  reporting on {calendar.month_name[month]} {year}")

    # 2. Fetch the whole month (proc is called once per day that has data)
    df = loader.fetch_store_month(year=year, month=month)
    print(f"Rows returned: {len(df)}  across {df['Date'].nunique() if not df.empty else 0} day(s)")
    if df.empty:
        print("No data returned for the latest month.")
        return

    # 3. Show the raw data as a table
    print("\n" + "=" * 80)
    print(f"STORE OPEN/CLOSE REPORT  |  {calendar.month_name[month]} {year}")
    print("=" * 80)
    print(tabulate(df, headers="keys", tablefmt="grid", showindex=False))

    # 4. Opening- and closing-outcome breakdowns (quick numeric summary)
    def _breakdown(title, col):
        if col not in df:
            return
        print(f"\n{title}:")
        for label, n in df[col].value_counts().items():
            print(f"  {label:<25} {n:>5}  ({n / len(df) * 100:5.1f}%)")

    _breakdown("Opening outcome breakdown", "Store Open Time Variance")
    _breakdown("Closing outcome breakdown", "Store Close Time Variance")

    # 5. AI insights
    print("\n" + "=" * 80)
    print("AI INSIGHTS")
    print("=" * 80)
    print(generate_insights(df))


if __name__ == "__main__":
    main()
