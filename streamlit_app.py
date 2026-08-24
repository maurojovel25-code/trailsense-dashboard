import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import create_engine, text
from streamlit_autorefresh import st_autorefresh

st.set_page_config(
    page_title="TRAILSENSE Dashboard",
    page_icon="🌿",
    layout="wide",
)

st_autorefresh(interval=10000, key="trailsense_refresh")

# -----------------------------
# EMQX TABLES CONNECTION
# -----------------------------
@st.cache_resource
def get_engine():
    cfg = st.secrets["database"]

    url = (
        f"mysql+pymysql://{cfg['username']}:{cfg['password']}"
        f"@{cfg['host']}:{cfg['port']}/{cfg['database']}"
    )

    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={
            "ssl_verify_cert": True,
            "ssl_verify_identity": True,
        },
    )


@st.cache_data(ttl=5)
def load_data():
    engine = get_engine()

    query = text("""
        SELECT
            `timestamp`,
            `id_paquete`,
            `temperatura_maxima`,
            `temperatura_minima`,
            `temperatura_ambiente`,
            `pt1`,
            `pt2`,
            `pt_max`,
            `movimiento`,
            `estado`,
            `zona`
        FROM `public`.`trailsense`
        ORDER BY `timestamp` DESC
        LIMIT 200
    """)

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        return df

    # EMQX Tables stores timestamp as milliseconds.
    df["fecha"] = pd.to_datetime(df["timestamp"], unit="ms", errors="coerce")

    numeric_columns = [
        "id_paquete",
        "temperatura_maxima",
        "temperatura_minima",
        "temperatura_ambiente",
        "pt1",
        "pt2",
        "pt_max",
        "movimiento",
        "estado",
    ]

    for col in numeric_columns:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df.sort_values("fecha")


# -----------------------------
# HEADER
# -----------------------------
st.title("🌿 TRAILSENSE")
st.caption("Monitoreo IoT en tiempo real · ESP32 → MQTT → EMQX → EMQX Tables")

try:
    df = load_data()
except Exception as e:
    st.error("No se pudo conectar con EMQX Tables.")
    st.info(
        "Revisa los Secrets de Streamlit: host, usuario, contraseña, "
        "base de datos y puerto 4002."
    )
    st.stop()

if df.empty:
    st.warning("No hay datos almacenados todavía.")
    st.stop()

latest = df.iloc[-1]

# -----------------------------
# LAST UPDATE
# -----------------------------
col_a, col_b = st.columns([3, 1])

with col_a:
    st.success("🟢 Conectado a EMQX Tables")

with col_b:
    st.metric("Paquetes almacenados", len(df))

st.divider()

# -----------------------------
# MAIN METRICS
# -----------------------------
c1, c2, c3, c4 = st.columns(4)

c1.metric(
    "🌡️ Temperatura ambiente",
    f"{latest['temperatura_ambiente']:.1f} °C",
)

c2.metric(
    "🔥 Temperatura máxima",
    f"{latest['temperatura_maxima']:.1f} °C",
)

c3.metric(
    "❄️ Temperatura mínima",
    f"{latest['temperatura_minima']:.1f} °C",
)

c4.metric(
    "📦 ID paquete",
    int(latest["id_paquete"]) if pd.notna(latest["id_paquete"]) else "—",
)

# -----------------------------
# STATUS
# -----------------------------
c1, c2, c3, c4 = st.columns(4)

zona = latest["zona"] if pd.notna(latest["zona"]) else "—"
estado = latest["estado"] if pd.notna(latest["estado"]) else "—"
movimiento = latest["movimiento"] if pd.notna(latest["movimiento"]) else 0

c1.metric("📍 Zona", str(zona))
c2.metric("⚡ Estado", str(estado))
c3.metric("🚶 Movimiento", f"{float(movimiento):.1f}")
c4.metric(
    "🕐 Última lectura",
    latest["fecha"].strftime("%H:%M:%S") if pd.notna(latest["fecha"]) else "—",
)

st.divider()

# -----------------------------
# TEMPERATURE CHART
# -----------------------------
st.subheader("📈 Temperaturas")

chart_df = df.copy()

fig = px.line(
    chart_df,
    x="fecha",
    y=[
        "temperatura_ambiente",
        "temperatura_maxima",
        "temperatura_minima",
    ],
    labels={
        "fecha": "Hora",
        "value": "Temperatura (°C)",
        "variable": "Medición",
    },
)

fig.update_layout(
    hovermode="x unified",
    legend_title_text="",
    margin=dict(l=10, r=10, t=20, b=10),
)

st.plotly_chart(fig, use_container_width=True)

# -----------------------------
# OTHER SENSOR VALUES
# -----------------------------
st.subheader("📊 Sensores")

s1, s2, s3 = st.columns(3)

s1.metric(
    "PT1",
    f"{float(latest['pt1']):.1f} %" if pd.notna(latest["pt1"]) else "—",
)

s2.metric(
    "PT2",
    f"{float(latest['pt2']):.1f} %" if pd.notna(latest["pt2"]) else "—",
)

s3.metric(
    "PT máximo",
    f"{float(latest['pt_max']):.1f} %" if pd.notna(latest["pt_max"]) else "—",
)

# -----------------------------
# RECENT DATA
# -----------------------------
st.subheader("📋 Últimas lecturas")

display_df = df.sort_values("fecha", ascending=False).head(20).copy()

display_df["fecha"] = display_df["fecha"].dt.strftime("%Y-%m-%d %H:%M:%S")

display_df = display_df[
    [
        "fecha",
        "id_paquete",
        "temperatura_ambiente",
        "temperatura_maxima",
        "temperatura_minima",
        "pt1",
        "pt2",
        "pt_max",
        "movimiento",
        "estado",
        "zona",
    ]
]

display_df.columns = [
    "Fecha",
    "Paquete",
    "Temp. ambiente",
    "Temp. máxima",
    "Temp. mínima",
    "PT1",
    "PT2",
    "PT max",
    "Movimiento",
    "Estado",
    "Zona",
]

st.dataframe(
    display_df,
    use_container_width=True,
    hide_index=True,
)

st.caption("🔄 El dashboard consulta nuevos datos automáticamente cada 10 segundos.")
