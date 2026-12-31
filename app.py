
from pathlib import Path
import json

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "master_2022_2024.csv"
EXCEL_PATH = BASE_DIR / "data" / "UP_2022_2024_AC_Comparison.xlsx"

# Same UP Assembly boundary source pattern used in the earlier UP Atlas project.
GEOJSON_URL = (
    "https://raw.githubusercontent.com/dculussoftwares/indiastats-cms/main/"
    "public/geojson/uttar-pradesh-assemblies.json"
)

PARTY_COLORS = {
    "BJP": "#FF8C00",
    "SP": "#D71920",
    "INC": "#2E73B8",
    "BSP": "#2454A6",
    "RLD": "#2E8B57",
    "SBSP": "#F0A500",
    "NISHAD": "#8C564B",
    "ADAL": "#B36B00",
    "ASPKR": "#4E79A7",
    "AITC": "#33A02C",
    "JDL": "#9467BD",
}

BAND_ORDER = ["0–5%", ">5–10%", ">10%"]
BAND_COLORS = {
    "0–5%": "#C6DBEF",
    ">5–10%": "#6BAED6",
    ">10%": "#2171B5",
}

st.set_page_config(
    page_title="UP Election Transition Atlas V2",
    page_icon="🗳️",
    layout="wide",
)

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.2rem; padding-bottom: 2rem;}
      div[data-testid="stMetric"] {
          background: white;
          border: 1px solid #e6e8ec;
          border-radius: 12px;
          padding: 12px 14px;
      }
      .note {
          color: #667085;
          font-size: 0.9rem;
          line-height: 1.5;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

@st.cache_data
def load_master():
    df = pd.read_csv(DATA_PATH)
    numeric_cols = [
        "AC No",
        "PC No 2024",
        "2022 Winner Votes",
        "2022 Winner Vote Share %",
        "2022 Runner-up Votes",
        "2022 Total EVM Votes",
        "2022 Margin Votes",
        "2022 Margin %",
        "2024 Lead Votes",
        "2024 Lead Vote Share %",
        "2024 Runner-up Votes",
        "2024 Total EVM Votes incl NOTA",
        "2024 Margin Votes",
        "2024 Margin %",
    ]
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    df["AC No"] = df["AC No"].astype(int)
    df["ac_id"] = df["AC No"].astype(str)
    return df


@st.cache_data(show_spinner="Loading Uttar Pradesh Assembly boundaries…")
def load_geojson():
    response = requests.get(GEOJSON_URL, timeout=45)
    response.raise_for_status()
    geo = response.json()

    mapped = 0
    candidate_keys = [
        "ac", "AC", "ac_no", "AC_NO", "ac_num", "AC_NUM",
        "constituency_no", "assembly_no", "assembly_number"
    ]

    for feature in geo.get("features", []):
        props = feature.setdefault("properties", {})
        ac_value = None

        for key in candidate_keys:
            if key in props:
                try:
                    ac_value = int(float(props[key]))
                    break
                except Exception:
                    pass

        if ac_value is None:
            for key, value in props.items():
                key_l = str(key).lower()
                if (
                    ("ac" in key_l or "assembly" in key_l or "constituency" in key_l)
                    and "name" not in key_l
                ):
                    try:
                        candidate = int(float(value))
                        if 1 <= candidate <= 403:
                            ac_value = candidate
                            break
                    except Exception:
                        pass

        if ac_value is not None:
            props["_ac_id"] = str(ac_value)
            mapped += 1

    if mapped < 350:
        raise ValueError(
            f"Only {mapped} constituency polygons could be linked to AC numbers. "
            "The boundary source may have changed."
        )

    return geo


def party_focus_status(frame, party):
    result = frame.copy()

    def classify(row):
        p22 = row["2022 Winner Party"]
        p24 = row["2024 Lead Party"]
        if p22 == party and p24 == party:
            return "Retained lead"
        if p22 == party and p24 != party:
            return "Lost lead"
        if p22 != party and p24 == party:
            return "New 2024 lead"
        return "Neither"

    result["Party focus status"] = result.apply(classify, axis=1)
    return result


def sp_section_a(frame):
    """2022 non-SP winner -> 2024 Lok Sabha AC-segment SP lead."""
    return frame[
        frame["2022 Winner Party"].ne("SP")
        & frame["2024 Lead Party"].eq("SP")
    ].copy()


def sp_section_b(frame):
    """2022 SP runner-up, non-SP winner, historical EVM margin <=10%."""
    return frame[
        frame["2022 Winner Party"].ne("SP")
        & frame["2022 Runner-up Party"].eq("SP")
        & frame["2022 Margin %"].le(10)
    ].copy()


def _ring_area_centroid(ring):
    """Return (area, lon, lat) for a GeoJSON exterior ring."""
    if not ring or len(ring) < 3:
        return 0.0, None, None
    area2 = 0.0
    cx6 = 0.0
    cy6 = 0.0
    pts = ring if ring[0] == ring[-1] else ring + [ring[0]]
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx6 += (x0 + x1) * cross
        cy6 += (y0 + y1) * cross
    if abs(area2) < 1e-12:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return 0.0, sum(xs) / len(xs), sum(ys) / len(ys)
    lon = cx6 / (3.0 * area2)
    lat = cy6 / (3.0 * area2)
    return abs(area2) / 2.0, lon, lat


def _feature_centroid(feature):
    geom = feature.get("geometry") or {}
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    candidates = []
    if gtype == "Polygon":
        if coords:
            candidates.append(coords[0])
    elif gtype == "MultiPolygon":
        for polygon in coords:
            if polygon:
                candidates.append(polygon[0])
    if not candidates:
        return None, None
    scored = [_ring_area_centroid(ring) for ring in candidates]
    scored = [x for x in scored if x[1] is not None]
    if not scored:
        return None, None
    _, lon, lat = max(scored, key=lambda x: x[0])
    return lat, lon


def geojson_centroids(geojson):
    centroids = {}
    for feature in geojson.get("features", []):
        ac_id = str(feature.get("properties", {}).get("_ac_id", ""))
        if not ac_id:
            continue
        lat, lon = _feature_centroid(feature)
        if lat is not None:
            centroids[ac_id] = (lat, lon)
    return centroids


def add_ac_labels(fig, label_df, geojson, label_size=10):
    """Overlay AC numbers at polygon centroids for a screenshot-friendly map."""
    if label_df.empty:
        return fig
    centroids = geojson_centroids(geojson)
    labels = label_df[["AC No", "ac_id"]].drop_duplicates().copy()
    labels["lat"] = labels["ac_id"].map(lambda x: centroids.get(str(x), (None, None))[0])
    labels["lon"] = labels["ac_id"].map(lambda x: centroids.get(str(x), (None, None))[1])
    labels = labels.dropna(subset=["lat", "lon"])
    if labels.empty:
        return fig

    # A small translucent white marker behind the number helps on light/dark fills.
    fig.add_trace(
        go.Scattermap(
            lat=labels["lat"],
            lon=labels["lon"],
            mode="markers+text",
            marker=dict(
                size=max(12, label_size + 5),
                color="rgba(255,255,255,0.76)",
            ),
            text=labels["AC No"].astype(int).astype(str),
            textposition="middle center",
            textfont=dict(size=label_size, color="#111827"),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    return fig


df = load_master()

st.title("Uttar Pradesh Election Transition Atlas — V2")
st.caption(
    "2022 Uttar Pradesh Assembly results compared with 2024 Lok Sabha "
    "candidate performance within each Assembly segment."
)

st.markdown(
    """
    <div class="note">
    <b>Important:</b> 2024 is a Lok Sabha election. “2024 lead” means the Lok Sabha
    candidate/party that received the most EVM votes inside that Vidhan Sabha segment;
    it is not a 2024 Assembly-election winner. The margin bands are historical
    descriptive bands only.
    </div>
    """,
    unsafe_allow_html=True,
)

# ------------------------------------------------------------------
# Sidebar
# ------------------------------------------------------------------
st.sidebar.header("Dashboard controls")

pc_options = ["All PCs"] + sorted(df["PC Name 2024"].dropna().unique().tolist())
selected_pc = st.sidebar.selectbox("Lok Sabha constituency", pc_options)

change_options = ["All", "Same party lead", "Changed party lead"]
selected_change = st.sidebar.selectbox("2022 → 2024 change", change_options)

p22_options = ["All parties"] + sorted(df["2022 Winner Party"].dropna().unique().tolist())
selected_p22 = st.sidebar.selectbox("2022 Assembly winner", p22_options)

p24_options = ["All parties"] + sorted(df["2024 Lead Party"].dropna().unique().tolist())
selected_p24 = st.sidebar.selectbox("2024 AC-segment leader", p24_options)

bands22 = st.sidebar.multiselect(
    "2022 historical margin band",
    BAND_ORDER,
    default=BAND_ORDER,
)

bands24 = st.sidebar.multiselect(
    "2024 historical margin band",
    BAND_ORDER,
    default=BAND_ORDER,
)

st.sidebar.divider()

all_parties = sorted(
    set(df["2022 Winner Party"].dropna().astype(str))
    | set(df["2024 Lead Party"].dropna().astype(str))
)
default_party_index = all_parties.index("SP") if "SP" in all_parties else 0
focus_party = st.sidebar.selectbox(
    "Party transition explorer",
    all_parties,
    index=default_party_index,
)

filtered = df.copy()

if selected_pc != "All PCs":
    filtered = filtered[filtered["PC Name 2024"].eq(selected_pc)]

if selected_change != "All":
    filtered = filtered[filtered["Historical Lead Change"].eq(selected_change)]

if selected_p22 != "All parties":
    filtered = filtered[filtered["2022 Winner Party"].eq(selected_p22)]

if selected_p24 != "All parties":
    filtered = filtered[filtered["2024 Lead Party"].eq(selected_p24)]

filtered = filtered[
    filtered["2022 Historical Margin Band"].isin(bands22)
    & filtered["2024 Historical Margin Band"].isin(bands24)
].copy()

# ------------------------------------------------------------------
# Tabs
# ------------------------------------------------------------------
overview_tab, map_tab, sp_lab_tab, transition_tab, explorer_tab, data_tab, custom_tab = st.tabs(
    [
        "Overview",
        "Interactive UP Map",
        "SP Map Lab — V2",
        "Party Transitions",
        "Constituency Explorer",
        "Data",
        "Custom AC List",
    ]
)

# ------------------------------------------------------------------
# Overview
# ------------------------------------------------------------------
with overview_tab:
    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Assembly constituencies", f"{len(filtered):,}")
    c2.metric(
        "Changed party lead",
        f"{(filtered['Historical Lead Change'] == 'Changed party lead').sum():,}",
    )
    c3.metric(
        "Median 2022 margin",
        f"{filtered['2022 Margin %'].median():.1f}%" if len(filtered) else "—",
    )
    c4.metric(
        "Median 2024 AC-segment margin",
        f"{filtered['2024 Margin %'].median():.1f}%" if len(filtered) else "—",
    )

    st.divider()

    left, right = st.columns(2)

    with left:
        counts22 = (
            filtered["2022 Winner Party"]
            .value_counts()
            .rename_axis("Party")
            .reset_index(name="ACs")
        )
        fig22 = px.bar(
            counts22,
            x="Party",
            y="ACs",
            text="ACs",
            color="Party",
            color_discrete_map=PARTY_COLORS,
            title="2022 Assembly winners",
        )
        fig22.update_layout(template="plotly_white", showlegend=False)
        st.plotly_chart(fig22, use_container_width=True)

    with right:
        counts24 = (
            filtered["2024 Lead Party"]
            .value_counts()
            .rename_axis("Party")
            .reset_index(name="AC segments")
        )
        fig24 = px.bar(
            counts24,
            x="Party",
            y="AC segments",
            text="AC segments",
            color="Party",
            color_discrete_map=PARTY_COLORS,
            title="2024 Lok Sabha AC-segment leaders",
        )
        fig24.update_layout(template="plotly_white", showlegend=False)
        st.plotly_chart(fig24, use_container_width=True)

    band_compare = pd.concat(
        [
            filtered["2022 Historical Margin Band"]
            .value_counts()
            .reindex(BAND_ORDER, fill_value=0)
            .rename("ACs")
            .rename_axis("Band")
            .reset_index()
            .assign(Year="2022 Assembly"),
            filtered["2024 Historical Margin Band"]
            .value_counts()
            .reindex(BAND_ORDER, fill_value=0)
            .rename("ACs")
            .rename_axis("Band")
            .reset_index()
            .assign(Year="2024 LS AC segment"),
        ],
        ignore_index=True,
    )

    fig_bands = px.bar(
        band_compare,
        x="Band",
        y="ACs",
        color="Year",
        barmode="group",
        text="ACs",
        category_orders={"Band": BAND_ORDER},
        title="Historical margin-band distribution",
    )
    fig_bands.update_layout(template="plotly_white")
    st.plotly_chart(fig_bands, use_container_width=True)

# ------------------------------------------------------------------
# Interactive Map
# ------------------------------------------------------------------
with map_tab:
    st.subheader("Interactive Uttar Pradesh Vidhan Sabha map")

    map_mode = st.radio(
        "Map layer",
        [
            "2022 Assembly winner",
            "2024 AC-segment leader",
            "2022 → 2024 change",
            "2022 historical margin band",
            "2024 historical margin band",
            f"{focus_party}: transition status",
        ],
        horizontal=True,
    )

    map_opt1, map_opt2 = st.columns([1, 2])
    with map_opt1:
        general_show_labels = st.checkbox("Show AC numbers", value=False, key="general_ac_labels")
    with map_opt2:
        general_label_size = st.slider("AC label size", 7, 16, 9, key="general_label_size")

    map_df = filtered.copy()

    try:
        geojson = load_geojson()

        if map_mode == "2022 Assembly winner":
            color_col = "2022 Winner Party"
            color_map = PARTY_COLORS
            category_orders = None
            legend_title = "2022 winner"

        elif map_mode == "2024 AC-segment leader":
            color_col = "2024 Lead Party"
            color_map = PARTY_COLORS
            category_orders = None
            legend_title = "2024 lead party"

        elif map_mode == "2022 → 2024 change":
            color_col = "Historical Lead Change"
            color_map = {
                "Same party lead": "#9ECAE1",
                "Changed party lead": "#3182BD",
            }
            category_orders = {
                "Historical Lead Change": ["Same party lead", "Changed party lead"]
            }
            legend_title = "Historical change"

        elif map_mode == "2022 historical margin band":
            color_col = "2022 Historical Margin Band"
            color_map = BAND_COLORS
            category_orders = {
                "2022 Historical Margin Band": BAND_ORDER
            }
            legend_title = "2022 margin band"

        elif map_mode == "2024 historical margin band":
            color_col = "2024 Historical Margin Band"
            color_map = BAND_COLORS
            category_orders = {
                "2024 Historical Margin Band": BAND_ORDER
            }
            legend_title = "2024 margin band"

        else:
            map_df = party_focus_status(map_df, focus_party)
            color_col = "Party focus status"
            color_map = {
                "Retained lead": "#4C78A8",
                "New 2024 lead": "#59A14F",
                "Lost lead": "#E15759",
                "Neither": "#D9D9D9",
            }
            category_orders = {
                "Party focus status": [
                    "Retained lead",
                    "New 2024 lead",
                    "Lost lead",
                    "Neither",
                ]
            }
            legend_title = f"{focus_party} status"

        hover_data = {
            "ac_id": False,
            "AC No": True,
            "PC Name 2024": True,
            "2022 Winner Party": True,
            "2022 Winner Candidate": True,
            "2022 Winner Vote Share %": ":.2f",
            "2022 Margin %": ":.2f",
            "2022 Historical Margin Band": True,
            "2024 Lead Party": True,
            "2024 AC-Segment Leader": True,
            "2024 Lead Vote Share %": ":.2f",
            "2024 Margin %": ":.2f",
            "2024 Historical Margin Band": True,
            "2022 → 2024 Transition": True,
        }

        fig_map = px.choropleth_map(
            map_df,
            geojson=geojson,
            locations="ac_id",
            featureidkey="properties._ac_id",
            color=color_col,
            color_discrete_map=color_map,
            category_orders=category_orders,
            hover_name="AC Name",
            hover_data=hover_data,
            map_style="carto-positron",
            center={"lat": 26.85, "lon": 80.95},
            zoom=5.35 if selected_pc == "All PCs" else 6.7,
            opacity=0.78,
            title=map_mode,
        )

        fig_map.update_layout(
            height=820,
            margin=dict(l=0, r=0, t=55, b=0),
            legend_title_text=legend_title,
        )

        if general_show_labels:
            fig_map = add_ac_labels(fig_map, map_df, geojson, general_label_size)

        st.plotly_chart(fig_map, use_container_width=True)

    except Exception as exc:
        st.error(
            "The map boundary file could not be loaded. "
            "The rest of the dashboard still works."
        )
        st.exception(exc)

    st.caption(
        "Hover over an Assembly constituency to compare the 2022 Assembly result "
        "with the 2024 Lok Sabha result inside the same Assembly segment."
    )

# ------------------------------------------------------------------
# SP Map Lab — V2
# ------------------------------------------------------------------
with sp_lab_tab:
    st.subheader("SP Map Lab — document-ready historical maps")
    st.markdown(
        """
        <div class="note">
        This tab keeps two separate historical buckets aligned with the Hindi brief.
        <b>खंड A</b> shows seats not won by SP in the 2022 Assembly election where SP
        led the corresponding Assembly segment in the 2024 Lok Sabha election.
        <b>खंड B</b> shows 2022 Assembly seats where SP was runner-up and the EVM margin
        was 10% or less. These are descriptive historical categories, not forecasts.
        </div>
        """,
        unsafe_allow_html=True,
    )

    section_choice = st.radio(
        "Choose report section",
        [
            "खंड A — नई 2024 SP बढ़त",
            "खंड B — 2022 में SP की करीबी हार",
        ],
        horizontal=True,
    )

    lab_controls1, lab_controls2, lab_controls3 = st.columns([1.4, 1, 1])
    with lab_controls1:
        lab_pc = st.selectbox(
            "Map scope",
            ["All Uttar Pradesh"] + sorted(df["PC Name 2024"].dropna().unique().tolist()),
            key="lab_pc",
        )
    with lab_controls2:
        lab_show_labels = st.checkbox("Show AC numbers", value=True, key="lab_show_labels")
    with lab_controls3:
        lab_label_size = st.slider("AC label size", 7, 16, 9, key="lab_label_size")

    style_label = st.selectbox(
        "Basemap style",
        ["Carto Positron", "White background", "OpenStreetMap"],
        index=0,
        key="lab_map_style",
    )
    style_map = {
        "Carto Positron": "carto-positron",
        "White background": "white-bg",
        "OpenStreetMap": "open-street-map",
    }

    if section_choice.startswith("खंड A"):
        bucket = sp_section_a(df)
        bands_available = BAND_ORDER
        selected_lab_bands = st.multiselect(
            "2024 historical margin bands shown",
            bands_available,
            default=bands_available,
            key="section_a_bands",
        )
        bucket = bucket[bucket["2024 Historical Margin Band"].isin(selected_lab_bands)].copy()

        view_mode = st.radio(
            "Colour highlighted seats by",
            ["2024 margin band", "2022 winner party", "Single SP-highlight"],
            horizontal=True,
            key="section_a_view",
        )

        all_a = sp_section_a(df)
        a0 = int((all_a["2024 Historical Margin Band"] == "0–5%").sum())
        a1 = int((all_a["2024 Historical Margin Band"] == ">5–10%").sum())
        a2 = int((all_a["2024 Historical Margin Band"] == ">10%").sum())
        overlap_ab = int((
            all_a["AC No"].isin(sp_section_b(df)["AC No"])
        ).sum())

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("New 2024 SP leads", len(all_a))
        k2.metric("0–5%", a0)
        k3.metric(">5–10%", a1)
        k4.metric(">10%", a2)
        k5.metric("Also in खंड B", overlap_ab)

        map_title = "खंड A — 2022 loss → 2024 SP AC-segment lead"
        lab_table_cols = [
            "AC No", "AC Name", "PC Name 2024", "2022 Winner Party",
            "2024 AC-Segment Leader", "2024 Lead Vote Share %",
            "2024 Margin Votes", "2024 Margin %", "2024 Historical Margin Band",
        ]

        plot_df = df.copy()
        plot_df["Map category"] = "Other ACs"
        selected_ids = set(bucket["AC No"].astype(int))
        if view_mode == "2024 margin band":
            category_map = bucket.set_index("AC No")["2024 Historical Margin Band"].to_dict()
            plot_df.loc[plot_df["AC No"].isin(selected_ids), "Map category"] = (
                plot_df.loc[plot_df["AC No"].isin(selected_ids), "AC No"].map(category_map)
            )
            color_map = {
                "Other ACs": "#E5E7EB",
                **BAND_COLORS,
            }
            category_order = ["Other ACs"] + BAND_ORDER
            legend_title = "2024 margin band"
        elif view_mode == "2022 winner party":
            category_map = bucket.set_index("AC No")["2022 Winner Party"].to_dict()
            plot_df.loc[plot_df["AC No"].isin(selected_ids), "Map category"] = (
                plot_df.loc[plot_df["AC No"].isin(selected_ids), "AC No"].map(category_map)
            )
            color_map = {"Other ACs": "#E5E7EB", **PARTY_COLORS}
            category_order = None
            legend_title = "2022 winner"
        else:
            plot_df.loc[plot_df["AC No"].isin(selected_ids), "Map category"] = "New 2024 SP lead"
            color_map = {"Other ACs": "#E5E7EB", "New 2024 SP lead": "#59A14F"}
            category_order = ["Other ACs", "New 2024 SP lead"]
            legend_title = "Historical status"

    else:
        bucket = sp_section_b(df)
        bands_available = ["0–5%", ">5–10%"]
        selected_lab_bands = st.multiselect(
            "2022 historical margin bands shown",
            bands_available,
            default=bands_available,
            key="section_b_bands",
        )
        bucket = bucket[bucket["2022 Historical Margin Band"].isin(selected_lab_bands)].copy()

        view_mode = st.radio(
            "Colour highlighted seats by",
            ["2022 close-loss margin", "2024 follow-up", "2022 winner party"],
            horizontal=True,
            key="section_b_view",
        )

        all_b = sp_section_b(df)
        b0 = int((all_b["2022 Historical Margin Band"] == "0–5%").sum())
        b1 = int((all_b["2022 Historical Margin Band"] == ">5–10%").sum())
        b_sp24 = int(all_b["2024 Lead Party"].eq("SP").sum())
        b_other24 = int(all_b["2024 Lead Party"].ne("SP").sum())

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("2022 SP close losses", len(all_b))
        k2.metric("0–5%", b0)
        k3.metric(">5–10%", b1)
        k4.metric("SP led segment in 2024", b_sp24)
        k5.metric("Other party led in 2024", b_other24)

        map_title = "खंड B — 2022 SP runner-up seats with margin ≤10%"
        lab_table_cols = [
            "AC No", "AC Name", "PC Name 2024", "2022 Winner Party",
            "2022 Winner Candidate", "2022 Winner Votes", "2022 Runner-up Candidate",
            "2022 Runner-up Votes", "2022 Margin Votes", "2022 Margin %",
            "2022 Historical Margin Band", "2024 Lead Party", "2024 AC-Segment Leader",
        ]

        plot_df = df.copy()
        plot_df["Map category"] = "Other ACs"
        selected_ids = set(bucket["AC No"].astype(int))
        if view_mode == "2022 close-loss margin":
            category_map = bucket.set_index("AC No")["2022 Historical Margin Band"].to_dict()
            plot_df.loc[plot_df["AC No"].isin(selected_ids), "Map category"] = (
                plot_df.loc[plot_df["AC No"].isin(selected_ids), "AC No"].map(category_map)
            )
            color_map = {
                "Other ACs": "#E5E7EB",
                "0–5%": "#BDD7E7",
                ">5–10%": "#3182BD",
            }
            category_order = ["Other ACs", "0–5%", ">5–10%"]
            legend_title = "2022 margin band"
        elif view_mode == "2024 follow-up":
            follow = bucket.assign(
                _follow=bucket["2024 Lead Party"].map(
                    lambda x: "SP led in 2024" if x == "SP" else "Other party led in 2024"
                )
            ).set_index("AC No")["_follow"].to_dict()
            plot_df.loc[plot_df["AC No"].isin(selected_ids), "Map category"] = (
                plot_df.loc[plot_df["AC No"].isin(selected_ids), "AC No"].map(follow)
            )
            color_map = {
                "Other ACs": "#E5E7EB",
                "SP led in 2024": "#59A14F",
                "Other party led in 2024": "#9C755F",
            }
            category_order = ["Other ACs", "SP led in 2024", "Other party led in 2024"]
            legend_title = "2024 AC-segment follow-up"
        else:
            category_map = bucket.set_index("AC No")["2022 Winner Party"].to_dict()
            plot_df.loc[plot_df["AC No"].isin(selected_ids), "Map category"] = (
                plot_df.loc[plot_df["AC No"].isin(selected_ids), "AC No"].map(category_map)
            )
            color_map = {"Other ACs": "#E5E7EB", **PARTY_COLORS}
            category_order = None
            legend_title = "2022 winner"

    # Optional PC scope applies to both context polygons and highlighted bucket.
    if lab_pc != "All Uttar Pradesh":
        plot_df = plot_df[plot_df["PC Name 2024"].eq(lab_pc)].copy()
        bucket = bucket[bucket["PC Name 2024"].eq(lab_pc)].copy()

    st.caption(f"Highlighted constituencies currently shown: {len(bucket)}")

    try:
        lab_geojson = load_geojson()
        lab_hover = {
            "ac_id": False,
            "AC No": True,
            "PC Name 2024": True,
            "2022 Winner Party": True,
            "2022 Runner-up Party": True,
            "2022 Margin %": ":.2f",
            "2024 Lead Party": True,
            "2024 Margin %": ":.2f",
        }

        lab_fig = px.choropleth_map(
            plot_df,
            geojson=lab_geojson,
            locations="ac_id",
            featureidkey="properties._ac_id",
            color="Map category",
            color_discrete_map=color_map,
            category_orders={"Map category": category_order} if category_order else None,
            hover_name="AC Name",
            hover_data=lab_hover,
            map_style=style_map[style_label],
            center={"lat": 26.85, "lon": 80.95},
            zoom=5.35 if lab_pc == "All Uttar Pradesh" else 6.7,
            opacity=0.86,
            title=map_title,
        )
        lab_fig.update_layout(
            height=840,
            margin=dict(l=0, r=0, t=55, b=0),
            legend_title_text=legend_title,
        )
        if lab_show_labels:
            lab_fig = add_ac_labels(lab_fig, bucket, lab_geojson, lab_label_size)
        st.plotly_chart(lab_fig, use_container_width=True)
    except Exception as exc:
        st.error("The map boundary file could not be loaded. The table/export below still works.")
        st.exception(exc)

    st.markdown("#### Seats shown on this map")
    display_bucket = bucket[lab_table_cols].sort_values("AC No")
    st.dataframe(
        display_bucket,
        use_container_width=True,
        hide_index=True,
        column_config={
            "2022 Margin %": st.column_config.NumberColumn(format="%.2f%%"),
            "2024 Margin %": st.column_config.NumberColumn(format="%.2f%%"),
            "2024 Lead Vote Share %": st.column_config.NumberColumn(format="%.2f%%"),
        },
    )
    lab_csv = display_bucket.to_csv(index=False).encode("utf-8-sig")
    file_stub = "section_A_new_2024_SP_leads" if section_choice.startswith("खंड A") else "section_B_2022_SP_close_losses"
    st.download_button(
        "Download seats shown (CSV)",
        lab_csv,
        file_name=f"{file_stub}.csv",
        mime="text/csv",
        key="lab_csv_download",
    )

# ------------------------------------------------------------------
# Party transitions
# ------------------------------------------------------------------
with transition_tab:
    st.subheader(f"{focus_party}: 2022 → 2024 historical transition")

    focus_df = party_focus_status(df, focus_party)

    status_counts = (
        focus_df["Party focus status"]
        .value_counts()
        .reindex(["Retained lead", "New 2024 lead", "Lost lead", "Neither"], fill_value=0)
    )

    a, b, c, d = st.columns(4)
    a.metric("Retained lead", int(status_counts["Retained lead"]))
    b.metric("New 2024 lead", int(status_counts["New 2024 lead"]))
    c.metric("Lost lead", int(status_counts["Lost lead"]))
    d.metric("Neither", int(status_counts["Neither"]))

    st.markdown(
        """
        <div class="note">
        “New 2024 lead” means the selected party did not win that Assembly seat in 2022
        but its Lok Sabha candidate led the same Assembly segment in 2024.
        </div>
        """,
        unsafe_allow_html=True,
    )

    focus_filter = st.selectbox(
        "Show constituencies",
        ["New 2024 lead", "Lost lead", "Retained lead", "All"],
    )

    shown = focus_df.copy()
    if focus_filter != "All":
        shown = shown[shown["Party focus status"].eq(focus_filter)]

    show_cols = [
        "AC No",
        "AC Name",
        "PC Name 2024",
        "Party focus status",
        "2022 Winner Party",
        "2022 Winner Vote Share %",
        "2022 Margin %",
        "2022 Historical Margin Band",
        "2024 Lead Party",
        "2024 Lead Vote Share %",
        "2024 Margin %",
        "2024 Historical Margin Band",
        "2022 → 2024 Transition",
    ]

    st.dataframe(
        shown[show_cols].sort_values(["Party focus status", "AC No"]),
        use_container_width=True,
        hide_index=True,
        column_config={
            "2022 Winner Vote Share %": st.column_config.NumberColumn(format="%.2f%%"),
            "2022 Margin %": st.column_config.NumberColumn(format="%.2f%%"),
            "2024 Lead Vote Share %": st.column_config.NumberColumn(format="%.2f%%"),
            "2024 Margin %": st.column_config.NumberColumn(format="%.2f%%"),
        },
    )

    csv_bytes = shown[show_cols].to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "Download selected transition table",
        csv_bytes,
        file_name=f"{focus_party}_2022_2024_transition.csv",
        mime="text/csv",
    )

# ------------------------------------------------------------------
# Constituency explorer
# ------------------------------------------------------------------
with explorer_tab:
    st.subheader("Constituency explorer")

    labels = (
        df[["AC No", "AC Name"]]
        .sort_values("AC No")
        .assign(label=lambda x: x["AC No"].astype(str) + " — " + x["AC Name"])
    )

    chosen_label = st.selectbox(
        "Choose a Vidhan Sabha constituency",
        labels["label"].tolist(),
    )
    chosen_ac = int(chosen_label.split(" — ", 1)[0])
    row = df.loc[df["AC No"].eq(chosen_ac)].iloc[0]

    st.markdown(f"### {int(row['AC No'])} — {row['AC Name']}")
    st.caption(f"2024 Lok Sabha constituency: {row['PC Name 2024']}")

    c1, c2 = st.columns(2)

    with c1:
        st.markdown("#### 2022 Assembly")
        st.write(
            f"**Winner:** {row['2022 Winner Candidate']} "
            f"({row['2022 Winner Party']})"
        )
        st.write(f"**Winner vote share:** {row['2022 Winner Vote Share %']:.2f}%")
        st.write(
            f"**Runner-up:** {row['2022 Runner-up Candidate']} "
            f"({row['2022 Runner-up Party']})"
        )
        st.write(
            f"**Margin:** {int(row['2022 Margin Votes']):,} votes "
            f"({row['2022 Margin %']:.2f}%)"
        )
        st.write(
            f"**Historical margin band:** "
            f"{row['2022 Historical Margin Band']}"
        )

    with c2:
        st.markdown("#### 2024 Lok Sabha — AC segment")
        st.write(
            f"**Segment leader:** {row['2024 AC-Segment Leader']} "
            f"({row['2024 Lead Party']})"
        )
        st.write(f"**Leader vote share:** {row['2024 Lead Vote Share %']:.2f}%")
        st.write(
            f"**Runner-up:** {row['2024 Runner-up Candidate']} "
            f"({row['2024 Runner-up Party']})"
        )
        st.write(
            f"**Lead margin:** {int(row['2024 Margin Votes']):,} votes "
            f"({row['2024 Margin %']:.2f}%)"
        )
        st.write(
            f"**Historical margin band:** "
            f"{row['2024 Historical Margin Band']}"
        )

    st.info(f"Historical transition: **{row['2022 → 2024 Transition']}**")

    compare = pd.DataFrame(
        {
            "Election": ["2022 Assembly", "2024 LS AC segment"],
            "Leading party": [row["2022 Winner Party"], row["2024 Lead Party"]],
            "Lead vote share %": [
                row["2022 Winner Vote Share %"],
                row["2024 Lead Vote Share %"],
            ],
            "Margin %": [row["2022 Margin %"], row["2024 Margin %"]],
        }
    )

    fig_compare = px.bar(
        compare,
        x="Election",
        y="Margin %",
        text_auto=".2f",
        title="Historical lead margin comparison",
    )
    fig_compare.update_layout(template="plotly_white", showlegend=False)
    st.plotly_chart(fig_compare, use_container_width=True)

# ------------------------------------------------------------------
# Data
# ------------------------------------------------------------------
with data_tab:
    st.subheader("Filtered constituency table")

    table_cols = [
        "AC No",
        "AC Name",
        "PC No 2024",
        "PC Name 2024",
        "2022 Winner Party",
        "2022 Winner Candidate",
        "2022 Winner Vote Share %",
        "2022 Margin Votes",
        "2022 Margin %",
        "2022 Historical Margin Band",
        "2024 Lead Party",
        "2024 AC-Segment Leader",
        "2024 Lead Vote Share %",
        "2024 Margin Votes",
        "2024 Margin %",
        "2024 Historical Margin Band",
        "2022 → 2024 Transition",
        "Historical Lead Change",
    ]

    st.dataframe(
        filtered[table_cols].sort_values("AC No"),
        use_container_width=True,
        hide_index=True,
        column_config={
            "2022 Winner Vote Share %": st.column_config.NumberColumn(format="%.2f%%"),
            "2022 Margin %": st.column_config.NumberColumn(format="%.2f%%"),
            "2024 Lead Vote Share %": st.column_config.NumberColumn(format="%.2f%%"),
            "2024 Margin %": st.column_config.NumberColumn(format="%.2f%%"),
        },
    )

    csv_data = filtered[table_cols].to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "Download filtered CSV",
        csv_data,
        file_name="UP_2022_2024_filtered.csv",
        mime="text/csv",
    )

    if EXCEL_PATH.exists():
        st.download_button(
            "Download full Excel analysis",
            EXCEL_PATH.read_bytes(),
            file_name=EXCEL_PATH.name,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

st.divider()
st.caption(
    "V2 historical descriptive dashboard. 2022 uses EVM votes for comparability with "
    "the 2024 Lok Sabha Assembly-segment EVM data. खंड A and खंड B are historical "
    "classification tools, not forecasts. Verify figures against original source files before publication."
)
with custom_tab:
    st.subheader("Custom AC list")
    st.caption("Enter Assembly constituency numbers separated by commas or spaces. This map ignores the sidebar filters and is not a forecast.")
    raw_custom = st.text_area("Assembly constituency numbers", placeholder="e.g. 1, 2, 3", key="custom_ac_numbers")
    tokens = raw_custom.replace(",", " ").split()
    invalid = [t for t in tokens if not t.isdecimal()]
    requested = {int(t) for t in tokens if t.isdecimal()}
    unknown = sorted(requested - set(df["AC No"]))
    if invalid: st.error("Invalid entries: " + ", ".join(invalid))
    if unknown: st.error("Unknown AC numbers: " + ", ".join(map(str, unknown)))
    if requested and not invalid and not unknown:
        try:
            custom_geo = load_geojson()
            geo_ids = {str(f.get("properties", {}).get("_ac_id", "")) for f in custom_geo.get("features", [])}
            missing_geometry = sorted(n for n in requested if str(n) not in geo_ids)
            if missing_geometry: st.error("No boundary found for AC numbers: " + ", ".join(map(str, missing_geometry)))
            if not missing_geometry:
                custom_df = df.drop_duplicates(subset=["AC No"]).copy()
                custom_df["List status"] = custom_df["AC No"].isin(requested).map({True: "Selected", False: "Other ACs"})
                selected_df = custom_df[custom_df["AC No"].isin(requested)].sort_values("AC No")
                st.success(f"{len(selected_df)} distinct ACs matched")
                show_custom_labels = st.checkbox("Show selected AC numbers", value=True, key="custom_ac_labels")
                fig_custom = px.choropleth_map(custom_df, geojson=custom_geo, locations="ac_id", featureidkey="properties._ac_id", color="List status", color_discrete_map={"Selected": "#e85d2a", "Other ACs": "#dce3e8"}, category_orders={"List status": ["Other ACs", "Selected"]}, hover_name="AC Name", hover_data={"ac_id": False, "AC No": True}, map_style="carto-positron", center={"lat": 26.85, "lon": 80.95}, zoom=5.8, opacity=0.8, title=f"Custom AC list: {len(selected_df)} constituencies")
                if show_custom_labels: fig_custom = add_ac_labels(fig_custom, selected_df, custom_geo, label_size=10)
                fig_custom.update_layout(height=700, margin=dict(l=0, r=0, t=45, b=0), legend_title_text="Custom list")
                st.plotly_chart(fig_custom, use_container_width=True, config={"displaylogo": False, "toImageButtonOptions": {"format": "png", "filename": "custom_ac_list", "scale": 3}})
                st.dataframe(selected_df[["AC No", "AC Name"]], hide_index=True, use_container_width=True)
        except Exception as exc:
            st.error(f"Could not draw the custom map: {exc}")
            