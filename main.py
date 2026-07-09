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
    print(f"STORE CLOSE REPORT  |  {calendar.month_name[month]} {year}")
    print("=" * 80)
    print(tabulate(df, headers="keys", tablefmt="grid", showindex=False))

    # 4. Closing-outcome breakdown (quick numeric summary)
    if "Time Out Variance" in df:
        print("\nClosing outcome breakdown:")
        counts = df["Time Out Variance"].value_counts()
        for label, n in counts.items():
            print(f"  {label:<25} {n:>5}  ({n / len(df) * 100:5.1f}%)")

    # 5. AI insights
    print("\n" + "=" * 80)
    print("AI INSIGHTS")
    print("=" * 80)
    print(generate_insights(df))


if __name__ == "__main__":
    main()
