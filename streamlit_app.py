import json
import threading
import uuid
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
# ==========================
# PRUEBA DE CONEXIÓN EMQX
# ==========================

try:
    db_cfg = st.secrets["database"]

    st.sidebar.success("✅ Secrets encontrados")

    st.sidebar.write("Host:", db_cfg["host"])
    st.sidebar.write("Puerto:", db_cfg["port"])
    st.sidebar.write("Base:", db_cfg["database"])

except Exception as e:
    st.sidebar.error("❌ Error leyendo Secrets")
    st.sidebar.code(str(e))
from sqlalchemy import create_engine, text
from streamlit_autorefresh import st_autorefresh

try:
    import paho.mqtt.client as mqtt
except Exception:
    mqtt = None


# ============================================================
# TRAILSENSE - DASHBOARD DE PRESENTACION
# ============================================================

st.set_page_config(
    page_title="TRAILSENSE | Monitoreo inteligente",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Refresco visual rápido. El frame llega por MQTT en paralelo.
st_autorefresh(interval=3000, key="trailsense_refresh")


# ============================================================
# ESTILO
# ============================================================

st.markdown(
    """
<style>
.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
    max-width: 1500px;
}

.hero {
    padding: 1.2rem 1.4rem;
    border-radius: 18px;
    border: 1px solid rgba(255,255,255,.08);
    background: linear-gradient(135deg, rgba(25,80,55,.35), rgba(15,25,38,.9));
}

.hero-title {
    font-size: 2.7rem;
    font-weight: 800;
    margin-bottom: .15rem;
}

.hero-sub {
    color: #aab4c3;
    font-size: 1rem;
}

.status-card {
    border-radius: 16px;
    padding: 1rem 1.2rem;
    border: 1px solid rgba(255,255,255,.08);
    background: rgba(20,27,38,.8);
}

.alert-card {
    border-radius: 18px;
    padding: 1.1rem 1.3rem;
    border: 1px solid rgba(255,255,255,.10);
    background: linear-gradient(135deg, rgba(26,36,50,.95), rgba(16,22,31,.95));
}

.small-muted {
    color: #9aa6b6;
    font-size: .88rem;
}

.big-state {
    font-size: 1.55rem;
    font-weight: 800;
}

.thermal-caption {
    text-align: center;
    color: #aab4c3;
    font-size: .88rem;
    margin-top: -1rem;
}

</style>
""",
    unsafe_allow_html=True,
)


# ============================================================
# SECRETS
# ============================================================

def secret_section(name):
    try:
        return st.secrets[name]
    except Exception:
        return {}


db_cfg = {
    "host": "mfae7071.aka.aws.cloud.emqxables.com",
    "port": 4002,
    "database": "public",
    "username": "HACK",
    "password": "HACK"
}

mqtt_cfg = {
    "host": "z010ec1e.ala.us-east-1.emqxsl.com",
    "port": 8883,
    "username": "HACK",
    "password": "HACK"
}


# ============================================================
# BASE DE DATOS EMQX TABLES
# ============================================================

@st.cache_resource
def get_engine():
    if not db_cfg:
        raise RuntimeError("Falta [database] en Streamlit Secrets.")

    url = (
        f"mysql+pymysql://{db_cfg['username']}:{db_cfg['password']}"
        f"@{db_cfg['host']}:{db_cfg['port']}/{db_cfg['database']}"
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

    query = text(
        """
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
        LIMIT 300
        """
    )

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        return df

    # EMQX entrega epoch en milisegundos (UTC).
    # Guatemala usa UTC-06:00 y no aplica horario de verano.
    df["fecha"] = (
        pd.to_datetime(
            df["timestamp"],
            unit="ms",
            errors="coerce",
            utc=True,
        )
        .dt.tz_convert("America/Guatemala")
        .dt.tz_localize(None)
    )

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
            df[col] = pd.to_numeric(
                df[col],
                errors="coerce",
            )

    return df.sort_values("fecha")


# ============================================================
# MQTT EN TIEMPO REAL PARA FRAME TERMICO
# ============================================================

@st.cache_resource
def get_live_mqtt():
    """
    Mantiene una conexión MQTT en segundo plano.
    Recibe:
      trailsense/thermal      -> 768 bytes
      trailsense/thermal/meta -> JSON
    """
    if mqtt is None:
        return None

    if not mqtt_cfg:
        return None

    state = {
        "frame": None,
        "meta": {},
        "connected": False,
        "last_frame_time": None,
        "error": None,
    }

    lock = threading.Lock()

    client_id = (
        "TRAILSENSE-DASHBOARD-"
        + uuid.uuid4().hex[:8]
    )

    client = mqtt.Client(client_id=client_id)

    def on_connect(client_obj, userdata, flags, rc):
        with lock:
            state["connected"] = rc == 0
            state["error"] = None if rc == 0 else f"MQTT rc={rc}"

        if rc == 0:
            client_obj.subscribe("trailsense/thermal", qos=0)
            client_obj.subscribe("trailsense/thermal/meta", qos=0)

    def on_disconnect(client_obj, userdata, rc):
        with lock:
            state["connected"] = False

    def on_message(client_obj, userdata, message):
        try:
            with lock:
                if message.topic == "trailsense/thermal":
                    if len(message.payload) == 768:
                        state["frame"] = np.frombuffer(
                            message.payload,
                            dtype=np.uint8,
                        ).copy()
                        state["last_frame_time"] = datetime.now()

                elif message.topic == "trailsense/thermal/meta":
                    state["meta"] = json.loads(
                        message.payload.decode("utf-8")
                    )
        except Exception as exc:
            with lock:
                state["error"] = str(exc)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    host = mqtt_cfg["host"]
    port = int(mqtt_cfg.get("port", 8883))
    username = mqtt_cfg["username"]
    password = mqtt_cfg["password"]

    client.username_pw_set(
        username,
        password,
    )

    # TLS validado por el sistema.
    client.tls_set()

    client.connect(
        host,
        port,
        keepalive=60,
    )

    client.loop_start()

    return {
        "client": client,
        "state": state,
        "lock": lock,
    }


# ============================================================
# FUNCIONES VISUALES
# ============================================================

def estado_texto(estado):
    estados = {
        0: (
            "NORMAL",
            "🟢",
            "No se observa una condición térmica relevante.",
        ),
        1: (
            "ACTIVIDAD TÉRMICA",
            "🟡",
            "Se detectó una variación o región térmica que merece atención.",
        ),
        2: (
            "POSIBLE PRESENCIA",
            "🟣",
            "La distribución térmica es compatible con una fuente de calor corporal.",
        ),
        3: (
            "AMBIENTE MUY FRÍO",
            "🔵",
            "Se detecta una condición térmica considerablemente fría.",
        ),
        4: (
            "CALOR ELEVADO",
            "🟠",
            "Se detectó un punto térmico muy caliente.",
        ),
        5: (
            "ALERTA DE INCENDIO",
            "🔴",
            "PT1 y PT2 superan simultáneamente el umbral configurado.",
        ),
    }

    return estados.get(
        int(estado) if pd.notna(estado) else 0,
        estados[0],
    )


def actividad_termica(temp_detectada):
    """
    Mapeo visual estable:
      <= 30 °C -> 0 %
      35 °C    -> 50 %
      >= 40 °C -> 100 %

    No representa una probabilidad matemática de presencia.
    Es un índice visual de intensidad térmica.
    """
    if pd.isna(temp_detectada):
        return 0

    return float(
        np.clip(
            np.interp(
                float(temp_detectada),
                [30.0, 40.0],
                [0.0, 100.0],
            ),
            0,
            100,
        )
    )


def interpretar(temp_detectada, ambiente, estado, terreno):
    delta = (
        float(temp_detectada) - float(ambiente)
        if pd.notna(temp_detectada) and pd.notna(ambiente)
        else 0
    )

    if int(estado) == 5:
        return (
            "🔥 Riesgo térmico crítico",
            "Los sensores PT y la cámara están reportando una condición que requiere revisión.",
        )

    if terreno:
        if temp_detectada < ambiente - 5:
            return (
                "❄️ Zona térmicamente fría",
                "La superficie presenta una temperatura claramente inferior al entorno. "
                "Puede ser una pista para inspeccionar humedad o cambio de superficie; "
                "no confirma lodo o lluvia por sí sola.",
            )

        if temp_detectada > ambiente + 8:
            return (
                "🔥 Anomalía térmica en superficie",
                "Se observa una región mucho más caliente que el ambiente.",
            )

        return (
            "🌱 Terreno sin anomalía térmica fuerte",
            "No se observa una diferencia térmica grande en el campo analizado.",
        )

    if int(estado) == 2 or temp_detectada >= 39:
        return (
            "👤 Posible presencia",
            "La cámara observa una región térmica compatible con una persona u otra fuente de calor corporal.",
        )

    if temp_detectada >= 35:
        return (
            "🌡️ Fuente térmica destacada",
            "Existe una región notablemente más caliente que el ambiente.",
        )

    if temp_detectada < 25:
        return (
            "❄️ Fuente térmica fría",
            "Existe una región considerablemente más fría. Puede corresponder a una superficie u objeto frío.",
        )

    return (
        "🟢 Condición térmica estable",
        "No se observa una anomalía térmica importante.",
    )


def build_thermal_figure(frame_bytes, meta, terrain_mode):
    temps = 15.0 + (
        frame_bytes.astype(np.float32) / 255.0
    ) * 30.0

    matrix = temps.reshape(24, 32)

    fig = go.Figure()

    fig.add_trace(
        go.Heatmap(
            z=matrix,
            x=list(range(32)),
            y=list(range(24)),
            zmin=15,
            zmax=45,
            zsmooth="best",
            colorscale=[
                [0.00, "#071A8C"],
                [0.18, "#0077C8"],
                [0.35, "#00B8A9"],
                [0.52, "#F2E94E"],
                [0.68, "#FF9F1C"],
                [0.84, "#F03A17"],
                [1.00, "#FFFFFF"],
            ],
            colorbar=dict(
                title="°C",
                thickness=14,
            ),
            hovertemplate=(
                "X: %{x}<br>"
                "Y: %{y}<br>"
                "Temperatura: %{z:.1f} °C"
                "<extra></extra>"
            ),
        )
    )

    # --------------------------------------------------------
    # Bounding box calculado por el gateway.
    # --------------------------------------------------------
    try:
        x1 = int(meta.get("bbox_x1", 0))
        y1 = int(meta.get("bbox_y1", 0))
        x2 = int(meta.get("bbox_x2", 31))
        y2 = int(meta.get("bbox_y2", 23))

        # Solo mostrar recuadro cuando existe una condición
        # que realmente merece resaltarse.
        estado = int(meta.get("estado", 0))

        if estado in (1, 2, 4, 5):
            fig.add_shape(
                type="rect",
                x0=x1 - 0.5,
                x1=x2 + 0.5,
                y0=y1 - 0.5,
                y1=y2 + 0.5,
                line=dict(
                    color="#FFFFFF",
                    width=3,
                ),
                fillcolor="rgba(255,255,255,0.04)",
            )

            fig.add_annotation(
                x=(x1 + x2) / 2,
                y=y1 - 1.2,
                text=(
                    "REGIÓN DETECTADA"
                    if terrain_mode
                    else (
                        "POSIBLE PRESENCIA"
                        if estado == 2
                        else "REGIÓN TÉRMICA"
                    )
                ),
                showarrow=False,
                font=dict(
                    size=13,
                    color="#FFFFFF",
                ),
                bgcolor="rgba(10,15,22,.85)",
                bordercolor="#FFFFFF",
                borderwidth=1,
            )
    except Exception:
        pass

    # Hotspot
    try:
        hx = int(meta.get("hotspot_x", 0))
        hy = int(meta.get("hotspot_y", 0))
        ht = float(meta.get("temperatura_maxima", 0))

        fig.add_trace(
            go.Scatter(
                x=[hx],
                y=[hy],
                mode="markers",
                marker=dict(
                    size=12,
                    symbol="cross",
                    color="#FFFFFF",
                    line=dict(width=2),
                ),
                name="Punto más caliente",
                hovertemplate=(
                    f"Punto más caliente: {ht:.1f} °C"
                    "<extra></extra>"
                ),
            )
        )
    except Exception:
        pass

    fig.update_layout(
        height=590,
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10,
        ),
        xaxis=dict(
            visible=False,
            fixedrange=True,
        ),
        yaxis=dict(
            visible=False,
            fixedrange=True,
            autorange="reversed",
            scaleanchor="x",
            scaleratio=1,
        ),
        showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )

    return fig


# ============================================================
# HEADER
# ============================================================

st.markdown(
    """
<div class="hero">
    <div class="hero-title">🌿 TRAILSENSE</div>
    <div class="hero-sub">
        Sistema de monitoreo inteligente · Visión térmica + sensores + LoRa + MQTT
    </div>
</div>
""",
    unsafe_allow_html=True,
)

st.write("")


# ============================================================
# CARGA DATOS
# ============================================================

db_error = None

try:
    df = load_data()
except Exception as exc:
    df = pd.DataFrame()
    db_error = str(exc)

live = None

try:
    live = get_live_mqtt()
except Exception as exc:
    live = None


# ============================================================
# MODO DE MONITOREO
# ============================================================

st.subheader("🎯 Modo de monitoreo")

mode_col, info_col = st.columns([1, 2])

with mode_col:
    terrain_mode = st.toggle(
        "🌱 Evaluación de terreno",
        value=False,
        help=(
            "Cambia la interpretación visual para analizar diferencias "
            "térmicas de superficies. No confirma por sí sola lluvia o lodo."
        ),
    )

with info_col:
    if terrain_mode:
        st.info(
            "🌱 Modo terreno: se resaltan anomalías térmicas de superficie "
            "y se evita interpretar automáticamente una fuente como persona."
        )
    else:
        st.info(
            "👤 Modo presencia: se priorizan regiones térmicas compatibles "
            "con personas, animales u otras fuentes de calor."
        )


# ============================================================
# DATOS ACTUALES
# ============================================================

if df.empty:
    st.warning(
        "No hay datos históricos disponibles todavía."
    )

    if db_error:
        st.caption(
            "Revisa los Secrets de [database] y la conexión a EMQX Tables."
        )

    latest = None
else:
    latest = df.iloc[-1]


# ============================================================
# FRAME EN VIVO
# ============================================================

frame_bytes = None
meta = {}

if live is not None:
    with live["lock"]:
        frame_bytes = (
            None
            if live["state"]["frame"] is None
            else live["state"]["frame"].copy()
        )
        meta = dict(live["state"]["meta"])


# ============================================================
# VALORES ACTUALES
# ============================================================

if latest is not None:

    ambiente = latest.get(
        "temperatura_ambiente",
        np.nan,
    )

    temp_detectada = latest.get(
        "temperatura_maxima",
        np.nan,
    )

    temp_minima = latest.get(
        "temperatura_minima",
        np.nan,
    )

    estado = latest.get(
        "estado",
        0,
    )

    if pd.isna(estado):
        estado = 0

else:

    ambiente = float(
        meta.get(
            "temperatura_ambiente",
            np.nan,
        )
    )

    temp_detectada = float(
        meta.get(
            "temperatura_maxima",
            np.nan,
        )
    )

    temp_minima = float(
        meta.get(
            "temperatura_minima",
            np.nan,
        )
    )

    estado = int(
        meta.get(
            "estado",
            0,
        )
    )


# Preferir metadata del frame para que imagen y números
# correspondan al mismo frame.
if meta:
    if "temperatura_maxima" in meta:
        temp_detectada = float(
            meta["temperatura_maxima"]
        )

    if "temperatura_minima" in meta:
        temp_minima = float(
            meta["temperatura_minima"]
        )

    if "temperatura_ambiente" in meta:
        amb_meta = float(
            meta["temperatura_ambiente"]
        )

        if amb_meta != -999:
            ambiente = amb_meta

    estado = int(
        meta.get(
            "estado",
            estado,
        )
    )


actividad = actividad_termica(
    temp_detectada
)

state_name, state_icon, state_desc = estado_texto(
    estado
)

interpretacion, explicacion = interpretar(
    temp_detectada,
    ambiente,
    estado,
    terrain_mode,
)


# ============================================================
# ESTADO PRINCIPAL
# ============================================================

st.markdown(
    f"""
<div class="alert-card">
    <div class="small-muted">ESTADO DEL ENTORNO</div>
    <div class="big-state">
        {state_icon} {interpretacion}
    </div>
    <div class="small-muted">
        {explicacion}
    </div>
</div>
""",
    unsafe_allow_html=True,
)

st.write("")


# ============================================================
# METRICAS
# ============================================================

m1, m2, m3, m4 = st.columns(4)

m1.metric(
    "🌡️ Temperatura ambiente",
    (
        f"{ambiente:.1f} °C"
        if pd.notna(ambiente)
        else "—"
    ),
)

m2.metric(
    "🎯 Temperatura detectada",
    (
        f"{temp_detectada:.1f} °C"
        if pd.notna(temp_detectada)
        else "—"
    ),
)

m3.metric(
    "📊 Nivel de actividad térmica",
    f"{actividad:.0f} %",
)

packet_value = (
    latest.get("id_paquete", "—")
    if latest is not None
    else "—"
)

m4.metric(
    "📦 Último paquete",
    (
        str(int(packet_value))
        if pd.notna(packet_value)
        and packet_value != "—"
        else "—"
    ),
)

st.caption(
    "El nivel de actividad térmica es un índice visual de 0–100 basado "
    "en la temperatura detectada: 30 °C = 0 % y 40 °C = 100 %. "
    "No representa una probabilidad matemática."
)


# ============================================================
# CAMARA TERMICA
# ============================================================

st.divider()

st.subheader("📷 Campo térmico en tiempo real")

if frame_bytes is not None:

    fig = build_thermal_figure(
        frame_bytes,
        meta,
        terrain_mode,
    )

    st.plotly_chart(
        fig,
        use_container_width=True,
        config={
            "displaylogo": False,
            "scrollZoom": False,
            "displayModeBar": False,
        },
    )

    st.markdown(
        """
<div class="thermal-caption">
    Azul = más frío · Verde = intermedio · Amarillo/Naranja = caliente ·
    Rojo/Blanco = muy caliente
</div>
""",
        unsafe_allow_html=True,
    )

    v1, v2, v3 = st.columns(3)

    v1.metric(
        "Mínimo del frame",
        f"{temp_minima:.1f} °C"
        if pd.notna(temp_minima)
        else "—",
    )

    v2.metric(
        "Máximo del frame",
        f"{temp_detectada:.1f} °C"
        if pd.notna(temp_detectada)
        else "—",
    )

    delta = (
        temp_detectada - ambiente
        if pd.notna(temp_detectada)
        and pd.notna(ambiente)
        else np.nan
    )

    v3.metric(
        "Diferencia térmica",
        f"{delta:+.1f} °C"
        if pd.notna(delta)
        else "—",
    )

else:

    st.warning(
        "La cámara térmica todavía no ha entregado un frame al dashboard."
    )

    st.caption(
        "El gateway debe recibir las 4 partes del frame y publicar "
        "trailsense/thermal por MQTT."
    )


# ============================================================
# ¿QUÉ ESTÁ DETECTANDO?
# ============================================================

st.divider()

st.subheader("🔎 ¿Qué está detectando TRAILSENSE?")

a1, a2, a3 = st.columns(3)

with a1:
    if estado == 2:
        st.success(
            "👤 POSIBLE PRESENCIA\n\n"
            "Región térmica compatible con una fuente corporal."
        )
    elif estado == 5:
        st.error(
            "🔥 ALERTA TÉRMICA\n\n"
            "Condición crítica reportada por sensores."
        )
    elif estado == 4:
        st.warning(
            "🔥 FUENTE MUY CALIENTE\n\n"
            "Punto térmico superior al umbral."
        )
    else:
        st.info(
            "🟢 SIN PRESENCIA TÉRMICA DESTACADA\n\n"
            "No hay una región corporal claramente identificada."
        )

with a2:
    if temp_detectada >= 39:
        st.warning(
            "🌡️ FUENTE TÉRMICA ALTA\n\n"
            f"Punto más caliente: {temp_detectada:.1f} °C."
        )
    elif temp_detectada < 25:
        st.info(
            "❄️ FUENTE TÉRMICA FRÍA\n\n"
            f"Lectura: {temp_detectada:.1f} °C."
        )
    else:
        st.success(
            "🌡️ COMPORTAMIENTO ESTABLE\n\n"
            "La lectura se mantiene cerca del entorno."
        )

with a3:
    if terrain_mode:
        st.info(
            "🌱 ANÁLISIS DE SUPERFICIE\n\n"
            "Se priorizan diferencias térmicas del terreno."
        )
    else:
        st.info(
            "🎯 ANÁLISIS DE PRESENCIA\n\n"
            "Se priorizan regiones térmicas compatibles con cuerpos."
        )


# ============================================================
# GRAFICA SIMPLE Y ENTENDIBLE
# ============================================================

st.divider()

st.subheader("📈 Evolución térmica")

if not df.empty:

    graph_df = df.tail(120).copy()

    fig2 = go.Figure()

    fig2.add_trace(
        go.Scatter(
            x=graph_df["fecha"],
            y=graph_df["temperatura_ambiente"],
            mode="lines",
            name="Ambiente",
        )
    )

    fig2.add_trace(
        go.Scatter(
            x=graph_df["fecha"],
            y=graph_df["temperatura_maxima"],
            mode="lines",
            name="Detectada",
        )
    )

    fig2.update_layout(
        height=360,
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10,
        ),
        hovermode="x unified",
        yaxis_title="Temperatura (°C)",
        xaxis_title="Hora",
        legend_title="",
    )

    st.plotly_chart(
        fig2,
        use_container_width=True,
        config={
            "displaylogo": False,
        },
    )


# ============================================================
# EVENTOS RECIENTES
# ============================================================

st.divider()

st.subheader("🚨 Eventos recientes")

if not df.empty:

    recent = (
        df.sort_values(
            "fecha",
            ascending=False,
        )
        .head(12)
        .copy()
    )

    for _, row in recent.iterrows():

        row_state = int(
            row["estado"]
            if pd.notna(row["estado"])
            else 0
        )

        name, icon, desc = estado_texto(
            row_state
        )

        temp = row["temperatura_maxima"]

        if pd.notna(row["fecha"]):
            hora = row["fecha"].strftime(
                "%H:%M:%S"
            )
        else:
            hora = "--:--:--"

        if pd.notna(temp):
            texto_temp = (
                f"{float(temp):.1f} °C"
            )
        else:
            texto_temp = "—"

        st.markdown(
            f"{icon} **{name}** · {hora} · "
            f"Temperatura detectada: **{texto_temp}**"
        )


# ============================================================
# DATOS TECNICOS
# ============================================================

with st.expander(
    "🔧 Ver datos técnicos"
):

    if not df.empty:

        technical = (
            df.sort_values(
                "fecha",
                ascending=False,
            )
            .head(20)
            .copy()
        )

        technical["fecha"] = (
            technical["fecha"]
            .dt.strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        )

        technical = technical[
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

        technical.columns = [
            "Fecha",
            "Paquete",
            "Temp. ambiente",
            "Temp. detectada",
            "Temp. mínima",
            "PT1",
            "PT2",
            "PT max",
            "Actividad",
            "Estado",
            "Zona técnica",
        ]

        st.dataframe(
            technical,
            use_container_width=True,
            hide_index=True,
        )

    if meta:
        st.json(meta)


# ============================================================
# FOOTER
# ============================================================

st.divider()

mqtt_status = (
    "🟢 cámara térmica conectada"
    if live is not None
    else "🟡 cámara térmica MQTT pendiente"
)

st.caption(
    f"🌿 TRAILSENSE · {mqtt_status} · "
    "ESP32 → LoRa → Gateway → MQTT → EMQX → Streamlit"
)
