# Intraday Volume Plotter

Usage:

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Run the plotter (defaults to `ES_5m_60d_FULL_ET.csv`):

```bash
python main.py --csv ES_5m_60d_FULL_ET.csv --out intraday.png
```

3. Optional inputs:
- `--sessions`: JSON file mapping session names to `HH:MM-HH:MM` ranges (ET).
- `--holidays`: CSV with columns `date,start,end,desc` to mark holiday hours.
- `--news`: CSV with columns `datetime,headline` to overlay vertical news markers.

The script aggregates volume by time-of-day (5-minute slices) across days and plots the mean volume curve, shading session ranges and optionally marking holidays/news.
