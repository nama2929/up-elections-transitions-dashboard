# UP Election Transition Atlas — V2

Interactive historical comparison of:

- **2022 Uttar Pradesh Assembly election results**
- **2024 Lok Sabha results at Assembly-segment level**

> 2024 values are Lok Sabha candidate performance within each Assembly segment. They are not 2024 Assembly-election results.

## New in V2

### SP Map Lab — document-ready maps

**खंड A — नई 2024 SP बढ़त**

Seats where SP did not win the 2022 Assembly seat but the SP Lok Sabha candidate led that Assembly segment in 2024.

Available views:
- 2024 historical margin band
- 2022 winner party
- single SP highlight
- optional AC-number labels
- filter to individual Lok Sabha constituencies
- CSV download of exactly the seats shown

**खंड B — 2022 में SP की करीबी हार**

Seats where SP was runner-up in 2022 and the EVM margin was 10% or less.

Available views:
- 2022 close-loss margin (0–5%, >5–10%)
- 2024 follow-up: SP led the AC segment vs another party led it
- 2022 winner party
- optional AC-number labels
- CSV download of exactly the seats shown

### Other V2 improvements

- AC-number overlay is also available on the general interactive map.
- Adjustable label size for screenshot-ready maps.
- Carto Positron, white-background and OpenStreetMap basemap options in SP Map Lab.
- Existing Overview, Party Transitions, Constituency Explorer, filters, Excel download and data table remain available.

## Historical bands

- 0–5%
- >5–10%
- >10%

These are descriptive historical categories, not forecasts or future seat ratings.

## Run on Windows

Double-click:

`start_windows.bat`

Or run manually:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

Streamlit normally opens at `http://localhost:8501`.

## Internet requirement

The UP Assembly boundary GeoJSON and map tiles are loaded online. Tables and non-map calculations use the packaged local data files.
