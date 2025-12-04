# app.py
# ===============================================
# Dashboard Interaktif: Risiko Stunting Kab. Bogor
# ===============================================

import streamlit as st
import geopandas as gpd
import pandas as pd
import folium
from streamlit_folium import st_folium

# ------------------------------------------------
# CONFIG STREAMLIT
# ------------------------------------------------
st.set_page_config(
    page_title="Peta Risiko Stunting Kabupaten Bogor",
    layout="wide"
)

# ------------------------------------------------
# LOAD DATA
# ------------------------------------------------
@st.cache_data
def load_data():
    gdf = gpd.read_file("stunting_prioritas.geojson")
    gdf["namakecamatan"] = gdf["namakecamatan"].astype(str)
    gdf["namakelurahan"] = gdf["namakelurahan"].astype(str)
    return gdf

gdf = load_data()

# ------------------------------------------------
# SIDEBAR – PENGATURAN
# ------------------------------------------------
st.sidebar.title("Pengaturan Peta")

map_type = st.sidebar.radio(
    "Jenis Peta:",
    ["Rate Risiko Stunting", "Cluster LISA", "Ranking Prioritas"],
    index=0
)

# Filter kecamatan
list_kec = sorted(gdf["namakecamatan"].unique())
select_all_kec = st.sidebar.checkbox("Tampilkan semua kecamatan", value=True)

if select_all_kec:
    selected_kec = list_kec
else:
    selected_kec = st.sidebar.multiselect(
        "Filter Kecamatan:",
        options=list_kec,
        help="Pilih minimal 1 kecamatan untuk menampilkan peta"
    )

gdf_filtered = gdf[gdf["namakecamatan"].isin(selected_kec)].copy()

rate_min = float(gdf["rate_risiko_per_1000"].min())
rate_max = float(gdf["rate_risiko_per_1000"].max())

# toggle label rank (khusus peta prioritas)
show_rank_labels = False

# Filter lanjutan per jenis peta
if map_type == "Rate Risiko Stunting":
    rate_range = st.sidebar.slider(
        "Batas rate risiko (per 1000 keluarga):",
        min_value=0.0,
        max_value=round(rate_max, 2),
        value=(rate_min, rate_max),
        step=10.0,
        help="Rate = (jumlah keluarga berisiko / total keluarga) × 1000"
    )
    gdf_filtered = gdf_filtered[
        (gdf_filtered["rate_risiko_per_1000"] >= rate_range[0]) &
        (gdf_filtered["rate_risiko_per_1000"] <= rate_range[1])
    ]

    total_kec = len(gdf[gdf["namakecamatan"].isin(selected_kec)])
    st.sidebar.caption(
        f"Kelurahan dalam rentang ini: **{len(gdf_filtered)}** "
        f"dari **{total_kec}** kelurahan terpilih."
    )

elif map_type == "Cluster LISA":
    cluster_options = ["High-High", "Low-Low", "High-Low", "Low-High", "Non-Signif"]
    selected_clusters = st.sidebar.multiselect(
        "Filter Cluster LISA:",
        options=cluster_options,
        default=cluster_options,
        help="High-High = hotspot, Low-Low = coldspot"
    )

    gdf_filtered = gdf_filtered[
        gdf_filtered["lisa_cluster_label"].isin(selected_clusters)
    ]

    # ringkasan hanya untuk cluster yang dipilih
    all_counts = gdf[gdf["namakecamatan"].isin(selected_kec)]["lisa_cluster_label"].value_counts()
    filt_counts = gdf_filtered["lisa_cluster_label"].value_counts()

    lines = ["**Jumlah kelurahan per cluster (sesuai filter):**"]
    for c in selected_clusters:
        total = int(all_counts.get(c, 0))
        sub = int(filt_counts.get(c, 0))
        lines.append(f"- {c}: **{sub}** (dari {total} di kecamatan terpilih)")
    st.sidebar.markdown("\n".join(lines))

elif map_type == "Ranking Prioritas":
    show_rank_labels = st.sidebar.checkbox(
        "Tampilkan nomor rank pada peta",
        value=False
    )
    top_n = st.sidebar.number_input(
        "TOP N prioritas (berdasarkan skor komposit):",
        min_value=1,
        max_value=int(gdf["rank_prioritas"].max()),
        value=50,
        step=1
    )
    only_top = st.sidebar.checkbox("Tampilkan hanya TOP N?", value=False)
    if only_top:
        gdf_filtered = gdf_filtered.nsmallest(top_n, "rank_prioritas")

    st.sidebar.caption(
        f"Kelurahan yang ditampilkan: **{len(gdf_filtered)}** "
        f"dari total **{len(gdf)}** kelurahan."
    )

# ------------------------------------------------
# HANDLING DATA KOSONG
# ------------------------------------------------
if len(selected_kec) == 0:
    st.warning("Silakan pilih **minimal satu kecamatan** pada panel sebelah kiri.")
    st.stop()

if gdf_filtered.empty:
    st.warning("Tidak ada data untuk kombinasi filter ini. Silakan periksa kembali pilihan kecamatan / filter lain.")
    st.stop()

df_filtered = pd.DataFrame(gdf_filtered.drop(columns="geometry"))

# ------------------------------------------------
# FUNGSI PEMBUAT PETA FOLIUM
# ------------------------------------------------
def make_map_rate(data: gpd.GeoDataFrame) -> folium.Map:
    center = [-6.6, 106.8]
    m = folium.Map(location=center, zoom_start=9, tiles="CartoDB positron")

    folium.Choropleth(
        geo_data=data.to_json(),
        data=data,
        columns=["namakelurahan", "rate_risiko_per_1000"],
        key_on="feature.properties.namakelurahan",
        fill_color="OrRd",
        fill_opacity=0.8,
        line_opacity=0.5,
        line_color="grey",
        legend_name="Rate risiko stunting per 1000 keluarga",
        nan_fill_opacity=0.1,
    ).add_to(m)

    folium.GeoJson(
        data.to_json(),
        name="Kelurahan",
        tooltip=folium.features.GeoJsonTooltip(
            fields=["namakelurahan", "namakecamatan",
                    "total_keluarga", "total_keluarga_risiko",
                    "rate_risiko_per_1000", "rank_risiko"],
            aliases=["Kelurahan", "Kecamatan",
                     "Total keluarga", "Keluarga berisiko",
                     "Rate/1000", "Rank rate"],
            localize=True
        ),
        style_function=lambda x: {"fillOpacity": 0, "color": "transparent"}
    ).add_to(m)

    return m


def make_map_lisa(data: gpd.GeoDataFrame) -> folium.Map:
    center = [-6.6, 106.8]
    m = folium.Map(location=center, zoom_start=9, tiles="CartoDB positron")

    cluster_colors = {
        "High-High": "#b2182b",
        "Low-Low": "#2166ac",
        "High-Low": "#ef8a62",
        "Low-High": "#67a9cf",
        "Non-Signif": "#d9d9d9"
    }

    def style_fn(feature):
        label = feature["properties"].get("lisa_cluster_label", "Non-Signif")
        color = cluster_colors.get(label, "#d9d9d9")
        return {
            "fillColor": color,
            "color": "grey",
            "weight": 0.4,
            "fillOpacity": 0.9,
        }

    folium.GeoJson(
        data.to_json(),
        style_function=style_fn,
        tooltip=folium.features.GeoJsonTooltip(
            fields=["namakelurahan", "namakecamatan",
                    "rate_risiko_per_1000",
                    "local_I", "local_p", "lisa_cluster_label"],
            aliases=["Kelurahan", "Kecamatan",
                     "Rate/1000", "Local Moran I",
                     "p-value (0–1)", "Cluster LISA"],
            localize=True
        )
    ).add_to(m)

    legend_html = """
    <div style="position: fixed; 
                bottom: 30px; left: 30px; width: 220px; 
                background-color: white; 
                border:2px solid grey; z-index:9999; font-size:12px;
                color: black;
                padding: 10px;">
        <b>Cluster LISA</b><br>
        <i style="background:#b2182b;width:10px;height:10px;float:left;margin-right:5px;"></i> High-High (hotspot)<br>
        <i style="background:#2166ac;width:10px;height:10px;float:left;margin-right:5px;"></i> Low-Low (coldspot)<br>
        <i style="background:#ef8a62;width:10px;height:10px;float:left;margin-right:5px;"></i> High-Low<br>
        <i style="background:#67a9cf;width:10px;height:10px;float:left;margin-right:5px;"></i> Low-High<br>
        <i style="background:#d9d9d9;width:10px;height:10px;float:left;margin-right:5px;"></i> Tidak signifikan
    </div>
    """
    m.get_root().html.add_child(folium.Element(legend_html))

    return m


def make_map_prioritas(data: gpd.GeoDataFrame, show_labels: bool = False) -> folium.Map:
    center = [-6.6, 106.8]
    m = folium.Map(location=center, zoom_start=9, tiles="CartoDB positron")

    folium.Choropleth(
        geo_data=data.to_json(),
        data=data,
        columns=["namakelurahan", "rank_prioritas"],
        key_on="feature.properties.namakelurahan",
        fill_color="YlOrRd_r",
        fill_opacity=0.85,
        line_opacity=0.5,
        line_color="grey",
        legend_name="Rank prioritas (1 = paling tinggi)",
        nan_fill_opacity=0.1,
    ).add_to(m)

    folium.GeoJson(
        data.to_json(),
        name="Kelurahan",
        tooltip=folium.features.GeoJsonTooltip(
            fields=["namakelurahan", "namakecamatan",
                    "rank_prioritas", "skor_prioritas",
                    "rate_risiko_per_1000",
                    "prop_air_tidak_layak", "prop_jamban_tidak_layak"],
            aliases=["Kelurahan", "Kecamatan",
                     "Rank prioritas", "Skor prioritas",
                     "Rate/1000", "Proporsi air tdk layak",
                     "Proporsi jamban tdk layak"],
            localize=True
        ),
        style_function=lambda x: {"fillOpacity": 0, "color": "transparent"}
    ).add_to(m)

    # label nomor rank di centroid (opsional)
    if show_labels:
        for _, row in data.iterrows():
            centroid = row.geometry.centroid
            folium.Marker(
                location=[centroid.y, centroid.x],
                icon=folium.DivIcon(
                    html=f"""
                    <div style="font-size:10px; color:black;
                                text-shadow: 1px 1px 2px white;
                                font-weight:bold;">
                        {int(row['rank_prioritas'])}
                    </div>
                    """
                )
            ).add_to(m)

    return m

# ------------------------------------------------
# HALAMAN UTAMA
# ------------------------------------------------
st.title("Peta Interaktif Risiko Stunting – Kabupaten Bogor")

st.markdown(
    """
    Aplikasi ini menampilkan **peta interaktif** keluarga berisiko stunting per kelurahan
    di Kabupaten Bogor berdasarkan data **PK-23** dan analisis spasial
    (Moran's I dan Local Indicators of Spatial Association / LISA).
    Gunakan panel sebelah kiri untuk mengatur jenis peta dan filter tampilan.
    """
)

# pilih peta
if map_type == "Rate Risiko Stunting":
    st.subheader("Peta Sebaran Rate Risiko Stunting per 1000 Keluarga")
    folium_map = make_map_rate(gdf_filtered)

elif map_type == "Cluster LISA":
    st.subheader("Peta Cluster LISA Risiko Stunting")
    folium_map = make_map_lisa(gdf_filtered)

else:
    st.subheader("Peta Ranking Prioritas Kelurahan untuk Intervensi Risiko Stunting")
    folium_map = make_map_prioritas(gdf_filtered, show_labels=show_rank_labels)

st_folium(folium_map, width=900, height=600)

# ------------------------------------------------
# TABEL RINGKASAN + PENJELASAN
# ------------------------------------------------
st.markdown("### Tabel Ringkasan Data (sesuai filter yang dipilih)")

if map_type == "Rate Risiko Stunting":
    cols = [
        "namakecamatan", "namakelurahan",
        "total_keluarga", "total_keluarga_risiko",
        "rate_risiko_per_1000", "rank_risiko"
    ]
    df_show = df_filtered[cols].copy()
    df_show["rate_risiko_per_1000"] = df_show["rate_risiko_per_1000"].round(1)
    st.dataframe(df_show.sort_values("rank_risiko"), use_container_width=True)

elif map_type == "Cluster LISA":
    cols = [
        "namakecamatan", "namakelurahan",
        "rate_risiko_per_1000",
        "local_I", "local_p", "lisa_cluster_label"
    ]
    df_show = df_filtered[cols].copy()
    df_show["rate_risiko_per_1000"] = df_show["rate_risiko_per_1000"].round(1)
    df_show["local_I"] = df_show["local_I"].round(3)
    df_show["local_p"] = df_show["local_p"].round(3)
    st.dataframe(
        df_show.sort_values(
            ["lisa_cluster_label", "rate_risiko_per_1000"],
            ascending=[True, False]
        ),
        use_container_width=True
    )

else:  # Ranking Prioritas
    cols = [
        "rank_prioritas",
        "namakecamatan", "namakelurahan",
        "rate_risiko_per_1000",
        "lisa_cluster_label",
        "prop_air_tidak_layak", "prop_jamban_tidak_layak",
        "skor_prioritas"
    ]
    df_show = df_filtered[cols].copy()
    df_show["rate_risiko_per_1000"] = df_show["rate_risiko_per_1000"].round(1)
    df_show["skor_prioritas"] = df_show["skor_prioritas"].round(3)
    df_show["prop_air_tidak_layak(%)"] = (df_show["prop_air_tidak_layak"] * 100).round(1)
    df_show["prop_jamban_tidak_layak(%)"] = (df_show["prop_jamban_tidak_layak"] * 100).round(1)
    df_show = df_show.drop(columns=["prop_air_tidak_layak", "prop_jamban_tidak_layak"])
    st.dataframe(df_show.sort_values("rank_prioritas"), use_container_width=True)

# ------------------------------------------------
# PENJELASAN INDIKATOR
# ------------------------------------------------
with st.expander("Penjelasan indikator & cara baca peta"):
    if map_type == "Rate Risiko Stunting":
        st.markdown(
            """
            ### Keterangan variabel utama

            - `total_keluarga`  
              Jumlah keluarga yang tercatat dalam PK-23 di kelurahan tersebut.

            - `total_keluarga_risiko`  
              Jumlah keluarga yang memiliki **flag risiko stunting = 1**
              (variabel `risiko_stunting` setelah dikonversi).

            - `rate_risiko_per_1000`  
              Dihitung sebagai:
            """
        )
        st.latex(
            r"\text{rate} = \frac{\text{total\_keluarga\_risiko}}{\text{total\_keluarga}} \times 1000"
        )
        st.markdown(
            """
            Artinya: **dari 1000 keluarga**, berapa rata-rata keluarga yang tergolong berisiko stunting.  
            Jadi **bukan persen**, tetapi *jumlah keluarga berisiko per 1000 keluarga*.

            - `rank_risiko`  
              Ranking berdasarkan `rate_risiko_per_1000`
              (1 = rate tertinggi di Kabupaten Bogor).

            Semakin merah warna pada peta, semakin tinggi rate keluarga berisiko stunting per 1000 keluarga.
            """
        )

    elif map_type == "Cluster LISA":
        st.markdown(
            """
            ### Indikator Local Moran & cluster

            - `local_I`  
              Nilai **Local Moran's I** per kelurahan.  
              Statistik **tanpa satuan** yang mengukur seberapa mirip nilai sebuah kelurahan
              dengan tetangga-tetangganya.

            - `local_p`  
              **p-value (0–1)** hasil uji signifikansi (berbasis simulasi).  
              Bukan persen. Umumnya dianggap signifikan jika `local_p < 0.05`.

            - `lisa_cluster_label`  
              Kategori cluster berdasarkan kombinasi nilai kelurahan & tetangganya:
              - **High-High (HH)** : kelurahan dengan rate tinggi dikelilingi tetangga tinggi (hotspot).
              - **Low-Low (LL)**   : kelurahan dengan rate rendah dikelilingi tetangga rendah (coldspot).
              - **High-Low (HL)**  : kelurahan tinggi di antara tetangga rendah (high outlier).
              - **Low-High (LH)**  : kelurahan rendah di antara tetangga tinggi (low outlier).
              - **Non-Signif**     : pola tidak signifikan secara statistik.

            ### Catatan Global Moran's I (seluruh kabupaten)

            - Moran's I ≈ **0.46**  
            - p-value  ≈ **0.000**

            Rule-of-thumb:

            - mendekati 0  → pola acak / tidak ada autokorelasi,  
            - 0 – 0.3      → autokorelasi spasial lemah,  
            - > 0.3 – 0.5    → autokorelasi spasial sedang,  
            - 0.5        → autokorelasi spasial kuat.

            Dengan nilai sekitar **0.46**, Kabupaten Bogor menunjukkan
            **autokorelasi spasial positif sedang–kuat**:
            kelurahan dengan risiko tinggi cenderung mengelompok dengan kelurahan tinggi lainnya,
            demikian pula kelurahan dengan risiko rendah (cluster).
            """
        )

    else:  # Ranking Prioritas
        st.markdown(
            """
            ### Indikator komposit untuk prioritas intervensi

            - `rate_risiko_per_1000`  
              Sama seperti pada peta pertama:
              jumlah keluarga berisiko per 1000 keluarga.

            - `prop_air_tidak_layak(%)`  
              Persentase keluarga dengan **sumber air minum tidak layak**.

            - `prop_jamban_tidak_layak(%)`  
              Persentase keluarga dengan **fasilitas jamban tidak layak**.

            - `skor_prioritas`  
              Skor komposit **tanpa satuan** yang menggabungkan:
              - Z-score rate risiko stunting,
              - Skor cluster LISA (High-High diberi bobot lebih besar),
              - Z-score risiko lingkungan (air & jamban tidak layak).

              Rumus sederhana:
            """
        )
        st.latex(
            r"\text{skor} = 0.5 \times z(\text{rate}) + 0.3 \times skor_{\text{LISA}} + 0.2 \times z(\text{lingkungan})"
        )
        st.markdown(
            """
            Nilainya berupa **bilangan desimal** (misalnya 1.218), bukan persen dan bukan ribuan.  
            Semakin besar nilai `skor_prioritas`, semakin tinggi prioritas intervensi.

            - `rank_prioritas`  
              Ranking berdasarkan `skor_prioritas`
              (1 = **kelurahan prioritas tertinggi** di seluruh Kabupaten Bogor).

            Pada peta, warna paling mencolok menunjukkan **prioritas intervensi paling tinggi**.
            """
        )
