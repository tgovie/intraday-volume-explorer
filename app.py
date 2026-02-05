# app.py
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from datetime import datetime

st.set_page_config(page_title="Volume Project 2026", layout="wide")

# Session killzones (ET) + colors (TradingView-like)
SESSIONS = {
    "Asia":   {"start": "20:00", "end": "00:00", "color": "rgba(0, 120, 255, 0.18)"},   # blue
    "London": {"start": "02:00", "end": "05:00", "color": "rgba(0, 180, 120, 0.18)"},   # green
    "NY AM":  {"start": "09:30", "end": "11:00", "color": "rgba(255, 70, 70, 0.20)"},   # red
    "NY Lunch":{"start":"12:00", "end": "13:00", "color": "rgba(255, 210, 60, 0.25)"},  # yellow
    "NY PM":  {"start": "13:30", "end": "16:00", "color": "rgba(150, 80, 200, 0.22)"},  # purple
}

CSV_FILES = [
    "ES_5m_60d_FULL_ET.csv",
    "NQ_5m_60d_FULL_ET.csv",
    "ES_5m_60d_0900_1200_ET.csv",
    "NQ_5m_60d_0900_1200_ET.csv",
]


# -----------------------------
# Data loading + transforms
# -----------------------------
@st.cache_data(show_spinner=False)
def read_5m_csv(path: str) -> pd.DataFrame:
    """
    Reads your Yahoo-style 5m futures CSV:
    - skips the 2 junk rows: 'Ticker,...' and 'Datetime,,,,,,'
    - renames first column to Datetime
    - parses timezone-offset timestamps and converts to US/Eastern
    """
    df = pd.read_csv(path, skiprows=[1, 2])
    df = df.rename(columns={df.columns[0]: "Datetime"})

    # keep only real datetime rows
    df["Datetime"] = df["Datetime"].astype(str).str.strip()
    df = df[df["Datetime"].str.match(r"^\d{4}-")].copy()

    dt = pd.to_datetime(df["Datetime"], errors="coerce", utc=True)
    df = df.loc[~dt.isna()].copy()
    df["Datetime"] = dt.loc[~dt.isna()].dt.tz_convert("US/Eastern")

    # normalize volume column to df["Volume"]
    if "Volume" in df.columns:
        df["Volume"] = pd.to_numeric(df["Volume"], errors="coerce").fillna(0)
    elif "volume" in df.columns:
        df["Volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0)
    else:
        raise ValueError(f"No Volume column found. Columns: {df.columns.tolist()}")

    return df


def apply_weekday_filter(df: pd.DataFrame, weekdays: list[str]) -> pd.DataFrame:
    map_num = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
    allowed = [map_num[w] for w in weekdays]
    return df[df["Datetime"].dt.weekday.isin(allowed)].copy()


def intraday_profile_mean(df: pd.DataFrame) -> pd.DataFrame:
    """
    Builds a 24h intraday profile (5-min buckets) of AVERAGE volume only.
    Returns a DataFrame with:
      - x_time (fake date 2000-01-01)
      - time_str (HH:MM)
      - mean (average volume for that 5m time-of-day)
    """
    df = df.copy()
    df["time_str"] = df["Datetime"].dt.strftime("%H:%M")

    grouped = df.groupby("time_str")["Volume"].mean().reset_index(name="mean")

    full_times = pd.date_range("2000-01-01 00:00", "2000-01-01 23:55", freq="5min")
    full = pd.DataFrame({"x_time": full_times})
    full["time_str"] = full["x_time"].dt.strftime("%H:%M")

    out = full.merge(grouped, on="time_str", how="left")
    out["mean"] = out["mean"].fillna(0)
    return out


def normalize_profile_mean(profile: pd.DataFrame, mode: str) -> pd.DataFrame:
    p = profile.copy()
    if mode == "Raw":
        return p
    if mode == "% of day (Mean)":
        total = p["mean"].sum()
        p["mean"] = (p["mean"] / total) * 100 if total > 0 else 0
        return p
    if mode == "Z-score (Mean)":
        mu = p["mean"].mean()
        sd = p["mean"].std()
        p["mean"] = (p["mean"] - mu) / sd if sd and sd > 0 else 0
        return p
    return p


# -----------------------------
# Plot helpers
# -----------------------------
def _t(hhmm: str) -> datetime:
    return datetime.strptime("2000-01-01 " + hhmm, "%Y-%m-%d %H:%M")


def add_session_boxes(fig: go.Figure, sessions: dict, show_labels: bool = True):
    for name, s in sessions.items():
        start = _t(s["start"])
        end = _t(s["end"])
        color = s["color"]

        def vrect(x0, x1):
            fig.add_vrect(
                x0=x0,
                x1=x1,
                fillcolor=color,
                opacity=1,
                layer="below",
                line_width=0,
            )

        # crosses midnight
        if end <= start:
            vrect(start, _t("23:59"))
            vrect(_t("00:00"), end)
            label_x = start + (_t("23:59") - start) / 2
        else:
            vrect(start, end)
            label_x = start + (end - start) / 2

        if show_labels:
            fig.add_annotation(
                x=label_x,
                y=0.98,
                xref="x",
                yref="paper",
                text=name,
                showarrow=False,
                font=dict(size=12, color="white"),
            )


def session_totals_from_profile(profile: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, s in SESSIONS.items():
        start = _t(s["start"])
        end = _t(s["end"])

        if end <= start:
            mask = (profile["x_time"] >= start) | (profile["x_time"] <= end)
        else:
            mask = (profile["x_time"] >= start) & (profile["x_time"] <= end)

        total = profile.loc[mask, "mean"].sum()
        rows.append((name, total))

    return pd.DataFrame(rows, columns=["Session", "Total (mean profile)"])


# -----------------------------
# UI
# -----------------------------
st.title("📈 Intraday Volume Explorer (Local)")

left, right = st.columns([1, 2], gap="large")

with left:
    mode = st.radio("Mode", ["Single dataset", "Overlay ES vs NQ"], index=0)

    normalize_mode = st.selectbox(
        "Normalize",
        ["Raw", "% of day (Mean)", "Z-score (Mean)"],
        index=0
    )

    weekdays = st.multiselect(
        "Day-of-week filter",
        ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        default=["Mon", "Tue", "Wed", "Thu", "Fri"]
    )

    show_sessions = st.checkbox("Show sessions", value=True)
    label_sessions = st.checkbox("Label sessions", value=True)

    if mode == "Single dataset":
        selected = st.selectbox("Choose dataset", CSV_FILES)
    else:
        st.caption("Overlay uses FULL files for clean comparison (ES_5m_60d_FULL_ET.csv vs NQ_5m_60d_FULL_ET.csv).")
        selected = None

with right:
    if mode == "Single dataset":
        df = read_5m_csv(selected)
        if weekdays:
            df = apply_weekday_filter(df, weekdays)

        profile = intraday_profile_mean(df)
        profile = normalize_profile_mean(profile, normalize_mode)

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=profile["x_time"],
            y=profile["mean"],
            mode="lines",
            name="Average Volume",
            line=dict(width=2)
        ))

        if show_sessions:
            add_session_boxes(fig, SESSIONS, show_labels=label_sessions)

        fig.update_layout(
            height=560,
            title=f"Intraday Volume Profile — {selected}",
            xaxis_title="Time of day (ET)",
            yaxis_title=("Volume" if normalize_mode == "Raw" else normalize_mode),
            hovermode="x unified",
            legend_title="",
        )
        fig.update_xaxes(tickformat="%H:%M")

        st.plotly_chart(fig, use_container_width=True)

        st.subheader("Session totals (mean profile)")
        totals = session_totals_from_profile(profile)
        st.dataframe(totals, use_container_width=True)

    else:
        es = read_5m_csv("ES_5m_60d_FULL_ET.csv")
        nq = read_5m_csv("NQ_5m_60d_FULL_ET.csv")

        if weekdays:
            es = apply_weekday_filter(es, weekdays)
            nq = apply_weekday_filter(nq, weekdays)

        es_p = normalize_profile_mean(intraday_profile_mean(es), normalize_mode)
        nq_p = normalize_profile_mean(intraday_profile_mean(nq), normalize_mode)

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=es_p["x_time"], y=es_p["mean"], mode="lines", name="ES Avg", line=dict(width=2)
        ))
        fig.add_trace(go.Scatter(
            x=nq_p["x_time"], y=nq_p["mean"], mode="lines", name="NQ Avg", line=dict(width=2)
        ))

        if show_sessions:
            add_session_boxes(fig, SESSIONS, show_labels=label_sessions)

        fig.update_layout(
            height=560,
            title="Overlay — ES vs NQ (Intraday Average)",
            xaxis_title="Time of day (ET)",
            yaxis_title=("Volume" if normalize_mode == "Raw" else normalize_mode),
            hovermode="x unified",
            legend_title="",
        )
        fig.update_xaxes(tickformat="%H:%M")

        st.plotly_chart(fig, use_container_width=True)

        st.subheader("Session totals (mean profile)")
        c1, c2 = st.columns(2)
        with c1:
            st.caption("ES")
            st.dataframe(session_totals_from_profile(es_p), use_container_width=True)
        with c2:
            st.caption("NQ")
            st.dataframe(session_totals_from_profile(nq_p), use_container_width=True)

with st.expander("Data preview"):
    if mode == "Single dataset":
        st.dataframe(df.head(50), use_container_width=True)
    else:
        st.write("Overlay mode: open the FULL datasets directly if you want row previews.")
