import argparse
from typing import Dict, Optional

import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

def read_5m_csv(path: str) -> pd.DataFrame:
    """
    Reads your Yahoo-style 5m futures CSV:
    - keeps the real header row
    - skips the 2 junk rows: 'Ticker,...' and 'Datetime,,,,,,'
    - renames first column to Datetime
    - parses timezone-offset timestamps and converts to US/Eastern
    """
    # Skip the two junk rows after the header
    df = pd.read_csv(path, skiprows=[1, 2])

    # First column contains timestamps but is named "Price" in your export
    df = df.rename(columns={df.columns[0]: "Datetime"})

    # Keep only rows that look like a datetime (start with YYYY-)
    df["Datetime"] = df["Datetime"].astype(str).str.strip()
    df = df[df["Datetime"].str.match(r"^\d{4}-")].copy()

    # Parse: timestamps already include offsets like -05:00, so utc=True is safe
    dt = dt = pd.to_datetime(df["Datetime"], utc=True, errors="coerce")


    # If anything didn't parse, print and drop (so script still runs)
    if dt.isna().any():
        bad = df.loc[dt.isna(), "Datetime"].head(20).to_list()
        print("\nWarning: dropping rows with unparseable Datetime (first 20 shown):")
        for v in bad:
            print("  ", v)

        df = df.loc[~dt.isna()].copy()
        dt = dt.loc[~dt.isna()]

    # Convert to NY time
    df["Datetime"] = dt.dt.tz_convert("US/Eastern")

    return df



def aggregate_by_time_of_day(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    # find volume column
    vol_col = None
    for c in ["Volume", "volume", "VOL"]:
        if c in df.columns:
            vol_col = c
            break
    if vol_col is None:
        raise ValueError(f"No Volume column found in CSV. Columns: {df.columns.tolist()}")

    df["time_str"] = df["Datetime"].dt.strftime("%H:%M")

    grouped = (
        df.groupby("time_str")[vol_col]
        .agg(mean="mean", median="median", sum="sum")
        .reset_index()
    )

    # create full 24h 5-min grid so the plot is continuous/clean
    full_times = pd.date_range("2000-01-01 00:00", "2000-01-01 23:55", freq="5min")
    full_df = pd.DataFrame({"x_time": full_times})
    full_df["time_str"] = full_df["x_time"].dt.strftime("%H:%M")

    merged = full_df.merge(grouped, on="time_str", how="left")

    # fill missing slots with 0 (or you can use NaN if you prefer gaps)
    merged[["mean", "median", "sum"]] = merged[["mean", "median", "sum"]].fillna(0)

    return merged


def shade_sessions(ax, sessions: Dict[str, str]):
    for name, rng in sessions.items():
        start_s, end_s = rng.split("-")
        start = pd.to_datetime("2000-01-01 " + start_s)
        end = pd.to_datetime("2000-01-01 " + end_s)

        if end <= start:
            # crosses midnight
            end_of_day = pd.to_datetime("2000-01-01 23:59")
            start_of_day = pd.to_datetime("2000-01-01 00:00")
            ax.axvspan(start, end_of_day, alpha=0.12)
            ax.axvspan(start_of_day, end, alpha=0.12)
            mid = start + (end_of_day - start) / 2
        else:
            ax.axvspan(start, end, alpha=0.12)
            mid = start + (end - start) / 2

        ax.text(
            mid,
            0.97,
            name,
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="top",
            fontsize=9,
        )


def plot_intraday(
    grouped: pd.DataFrame,
    title: str,
    sessions: Dict[str, str],
    outpath: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(14, 5))

    ax.plot(grouped["x_time"], grouped["mean"], label="Mean Volume")
    ax.plot(grouped["x_time"], grouped["median"], label="Median Volume", alpha=0.8)

    shade_sessions(ax, sessions)

    ax.set_title(title)
    ax.set_xlabel("Time of day (ET)")
    ax.set_ylabel("Volume")

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))
    plt.xticks(rotation=45)

    ax.legend()
    plt.tight_layout()

    if outpath:
        plt.savefig(outpath, dpi=150)
        print(f"Saved: {outpath}")
    else:
        plt.show()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="ES_5m_60d_FULL_ET.csv", help="5m CSV file path")
    parser.add_argument("--out", default="intraday_volume.png", help="output image path")
    args = parser.parse_args()

    df = read_5m_csv(args.csv)
    grouped = aggregate_by_time_of_day(df)

    # sessions from your screenshot (ET)
    sessions = {
        "Asia": "20:00-00:00",
        "London": "02:00-05:00",
        "NY AM": "09:30-11:00",
        "NY Lunch": "12:00-13:00",
        "NY PM": "13:30-16:00",
    }

    plot_intraday(grouped, title=f"Intraday Volume Profile — {args.csv}", sessions=sessions, outpath=args.out)


if __name__ == "__main__":
    main()