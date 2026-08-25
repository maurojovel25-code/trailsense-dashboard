import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import create_engine, text
from streamlit_autorefresh import st_autorefresh

# ============================================================
# TRAILSENSE
# ESP32 -> MQTT -> EMQX -> EMQX Tables -> Streamlit
# ============================================================

st.set_page_config(
    page_title="TRAILSENSE",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Actualización automática cada 10 segundos
st_autorefresh(interval=10000, key="trailsense_refresh")


# ============================================================
# ESTILOS
# ============================================================

st.markdown("""
<style>
.block-container {
    padding-top: 2rem;
    padding-bottom: 3rem;
    max-width: 1500px;
}

.hero {
    padding: 1.5rem;
    border-radius: 18px;
    background: linear-gradient(135deg, #10251a, #17472d);
    border: 1px solid rgba(80,190,120,.25);
    margin-bottom: 1rem;
}

.hero h1 {
    margin: 0;
    font-size: 2.5rem;
}

.hero p {
    margin: .4rem 0 0;
    color: #b9c8c0;
}

.event-card {
    padding: 1.35rem 1.5rem;
    border-radius: 18px;
    background: #111821;
    border: 1px solid #293541;
    border-left: 6px solid #2ecc71;
    margin: .5rem 0 1.2rem;
}

.event-card.warning {
    border-left-color: #f1c40f;
}

.event-card.danger {
    border-left-color: #e74c3c;
}

.event-title {
    font-size: 1.5rem;
    font-weight: 700;
}

.event-subtitle {
    color: #aebbc5;
    margin-top: .3rem;
}
</style>
""", unsafe_allow_html=True)


# ============================================================
# CONEXIÓN A EMQX TABLES
# ============================================================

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
        LIMIT 300
    """)

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        return df

    df["fecha"] = pd.to_datetime(
        df["timestamp"],
        unit="ms",
        errors="coerce"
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
                errors="coerce"
            )

    return df.sort_values("fecha").reset_index(drop=True)


def number(value, default=0.0):
    try:
        if pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


# ============================================================
# ENCABEZADO
# ============================================================

st.markdown("""
<div class="hero">
    <h1>🌿 TRAILSENSE</h1>
    <p>Percepción y monitoreo inteligente de entornos naturales</p>
</div>
""", unsafe_allow_html=True)


# ============================================================
# CARGAR DATOS
# ============================================================

try:
    df = load_data()

except Exception:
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


# ============================================================
# MODO DE MONITOREO
# ============================================================

st.subheader("🎯 Modo de monitoreo")

mode = st.radio(
    "Selecciona el objetivo del análisis",
    [
        "👤 Presencia / actividad",
        "🌱 Evaluación de terreno",
    ],
    horizontal=True,
    label_visibility="collapsed",
)


# ============================================================
# MODO PRESENCIA / ACTIVIDAD
# ============================================================

if mode == "👤 Presencia / actividad":

    threshold = st.slider(
        "Umbral de actividad",
        min_value=1,
        max_value=100,
        value=20,
        help="A partir de este nivel se considera actividad potencial.",
    )

    movement = number(latest["movimiento"])

    detected = movement >= threshold


    # --------------------------------------------------------
    # ESTADO PRINCIPAL
    # --------------------------------------------------------

    if detected:

        st.markdown("""
        <div class="event-card">
            <div class="event-title">
                👤 PRESENCIA / ACTIVIDAD DETECTADA
            </div>

            <div class="event-subtitle">
                El sistema registra actividad por encima
                del umbral configurado.
            </div>
        </div>
        """, unsafe_allow_html=True)

    else:

        st.markdown("""
        <div class="event-card">
            <div class="event-title">
                🟢 SIN ACTIVIDAD SIGNIFICATIVA
            </div>

            <div class="event-subtitle">
                No se registra actividad por encima
                del umbral actual.
            </div>
        </div>
        """, unsafe_allow_html=True)


    # --------------------------------------------------------
    # MÉTRICAS PRINCIPALES
    # --------------------------------------------------------

    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "🚶 Nivel de actividad",
        f"{movement:.1f} %"
    )

    c2.metric(
        "🌡️ Temperatura ambiente",
        f"{number(latest['temperatura_ambiente']):.1f} °C"
    )

    c3.metric(
        "🔥 Temperatura máxima",
        f"{number(latest['temperatura_maxima']):.1f} °C"
    )

    c4.metric(
        "📦 Último paquete",
        int(latest["id_paquete"])
        if pd.notna(latest["id_paquete"])
        else "—"
    )


    st.divider()


    # --------------------------------------------------------
    # INTERPRETACIÓN
    # --------------------------------------------------------

    st.subheader("🔎 ¿Qué está detectando TRAILSENSE?")

    if detected:

        reason1 = "👤 Actividad por encima del umbral"

    else:

        reason1 = "🟢 Actividad por debajo del umbral"


    temp_max = number(latest["temperatura_maxima"])

    if temp_max >= 40:

        reason2 = "🔥 Temperatura máxima elevada"

    elif temp_max >= 35:

        reason2 = "🟡 Temperatura moderadamente elevada"

    else:

        reason2 = "🌡️ Temperatura sin anomalía importante"


    state = latest["estado"]

    if pd.notna(state):

        try:

            if float(state).is_integer():

                state_text = str(int(state))

            else:

                state_text = str(state)

        except Exception:

            state_text = str(state)

        reason3 = f"⚡ Estado del dispositivo: {state_text}"

    else:

        reason3 = "⚡ Estado no disponible"


    r1, r2, r3 = st.columns(3)

    r1.info(reason1)
    r2.info(reason2)
    r3.info(reason3)


    # --------------------------------------------------------
    # GRÁFICA DE ACTIVIDAD
    # --------------------------------------------------------

    st.subheader("📈 Actividad detectada")

    activity_df = df[
        ["fecha", "movimiento"]
    ].copy()

    activity_df["movimiento"] = pd.to_numeric(
        activity_df["movimiento"],
        errors="coerce"
    )

    fig_activity = px.line(
        activity_df,
        x="fecha",
        y="movimiento",
        labels={
            "fecha": "Hora",
            "movimiento": "Actividad"
        }
    )

    fig_activity.update_layout(
        hovermode="x unified",
        xaxis_title="",
        yaxis_title="Nivel de actividad",
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10
        )
    )

    st.plotly_chart(
        fig_activity,
        use_container_width=True
    )


    # --------------------------------------------------------
    # TEMPERATURA
    # --------------------------------------------------------

    st.subheader("🌡️ Condiciones ambientales")

    temp_df = df[
        [
            "fecha",
            "temperatura_ambiente",
            "temperatura_maxima",
            "temperatura_minima"
        ]
    ].copy()

    fig_temp = px.line(
        temp_df,
        x="fecha",
        y=[
            "temperatura_ambiente",
            "temperatura_maxima",
            "temperatura_minima"
        ],
        labels={
            "fecha": "Hora",
            "value": "Temperatura °C",
            "variable": "Medición"
        }
    )

    fig_temp.update_layout(
        hovermode="x unified",
        xaxis_title="",
        yaxis_title="Temperatura °C",
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10
        )
    )

    st.plotly_chart(
        fig_temp,
        use_container_width=True
    )


# ============================================================
# MODO TERRENO
# ============================================================

else:

    temp = number(
        latest["temperatura_ambiente"]
    )

    pt1 = number(
        latest["pt1"]
    )

    pt2 = number(
        latest["pt2"]
    )

    ptmax = number(
        latest["pt_max"]
    )


    # --------------------------------------------------------
    # ÍNDICE EXPERIMENTAL
    # --------------------------------------------------------

    score = 0

    reasons = []


    # Temperatura

    if temp >= 35:

        score += 25

        reasons.append(
            "🌡️ Temperatura ambiental elevada"
        )

    elif temp >= 32:

        score += 10

        reasons.append(
            "🌡️ Temperatura ambiental por encima de lo habitual"
        )


    # Diferencia entre PT1 y PT2

    difference = abs(
        pt1 - pt2
    )

    if difference >= 40:

        score += 40

        reasons.append(
            "📊 Diferencia importante entre PT1 y PT2"
        )

    elif difference >= 20:

        score += 20

        reasons.append(
            "📊 Variación entre PT1 y PT2"
        )


    # Cambios recientes

    if len(df) >= 10:

        recent = df.tail(10)


        recent_temp = pd.to_numeric(
            recent["temperatura_ambiente"],
            errors="coerce"
        ).mean()


        if (
            pd.notna(recent_temp)
            and abs(temp - recent_temp) >= 3
        ):

            score += 15

            reasons.append(
                "📈 Cambio reciente de temperatura"
            )


        recent_ptmax = pd.to_numeric(
            recent["pt_max"],
            errors="coerce"
        ).mean()


        if (
            pd.notna(recent_ptmax)
            and abs(ptmax - recent_ptmax) >= 20
        ):

            score += 20

            reasons.append(
                "📈 Cambio anormal en PT máximo"
            )


    score = min(
        score,
        100
    )


    # --------------------------------------------------------
    # ESTADO DEL TERRENO
    # --------------------------------------------------------

    if score >= 70:

        condition = "🔴 POSIBLE ANOMALÍA"

        css_class = "danger"

    elif score >= 40:

        condition = "🟡 REVISAR CONDICIONES"

        css_class = "warning"

    else:

        condition = "🟢 CONDICIONES ESTABLES"

        css_class = ""


    st.markdown(
        f"""
        <div class="event-card {css_class}">

            <div class="event-title">
                {condition}
            </div>

            <div class="event-subtitle">
                Evaluación experimental basada
                en las lecturas disponibles.
            </div>

        </div>
        """,
        unsafe_allow_html=True
    )


    # --------------------------------------------------------
    # MÉTRICAS
    # --------------------------------------------------------

    c1, c2, c3, c4 = st.columns(4)


    c1.metric(
        "🌱 Índice de anomalía",
        f"{score}/100"
    )


    c2.metric(
        "🌡️ Temperatura",
        f"{temp:.1f} °C"
    )


    c3.metric(
        "📊 PT máximo",
        f"{ptmax:.1f}"
    )


    c4.metric(
        "📍 Zona",
        str(latest["zona"])
        if pd.notna(latest["zona"])
        else "—"
    )


    st.divider()


    # --------------------------------------------------------
    # EXPLICACIÓN
    # --------------------------------------------------------

    st.subheader(
        "🌱 ¿Por qué se generó esta evaluación?"
    )


    if reasons:

        for reason in reasons:

            st.info(reason)

    else:

        st.success(
            "No se detectaron cambios relevantes."
        )


    st.warning(
        "Este modo es experimental. Con los sensores actuales "
        "no se debe afirmar que el sistema detecta lodo o fango "
        "directamente. Para ello se requiere calibrar PT1, PT2 "
        "y PT máximo con mediciones reales."
    )


    # --------------------------------------------------------
    # SENSORES
    # --------------------------------------------------------

    st.subheader(
        "📊 Lecturas de sensores"
    )


    s1, s2, s3 = st.columns(3)


    s1.metric(
        "PT1",
        f"{pt1:.1f}"
    )


    s2.metric(
        "PT2",
        f"{pt2:.1f}"
    )


    s3.metric(
        "PT máximo",
        f"{ptmax:.1f}"
    )


    # --------------------------------------------------------
    # GRÁFICA PT
    # --------------------------------------------------------

    pt_df = df[
        [
            "fecha",
            "pt1",
            "pt2",
            "pt_max"
        ]
    ].copy()


    for col in [
        "pt1",
        "pt2",
        "pt_max"
    ]:

        pt_df[col] = pd.to_numeric(
            pt_df[col],
            errors="coerce"
        )


    fig_pt = px.line(
        pt_df,
        x="fecha",
        y=[
            "pt1",
            "pt2",
            "pt_max"
        ],
        labels={
            "fecha": "Hora",
            "value": "Lectura",
            "variable": "Sensor"
        }
    )


    fig_pt.update_layout(
        hovermode="x unified",
        xaxis_title="",
        yaxis_title="Lectura",
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10
        )
    )


    st.plotly_chart(
        fig_pt,
        use_container_width=True
    )


# ============================================================
# EVENTOS RECIENTES
# ============================================================

st.divider()

st.subheader(
    "🚨 Eventos recientes"
)


recent = df.sort_values(
    "fecha",
    ascending=False
).head(12)


for _, row in recent.iterrows():

    movement = number(
        row["movimiento"]
    )


    if pd.notna(row["zona"]):

        zone = str(
            row["zona"]
        )

    else:

        zone = "Zona no definida"


    if pd.notna(row["fecha"]):

        time = row["fecha"].strftime(
            "%H:%M:%S"
        )

    else:

        time = "--:--:--"


    if movement >= 20:

        icon = "👤"

        event = "Actividad detectada"

    else:

        icon = "🟢"

        event = "Sin actividad significativa"


    st.write(
        f"{icon} **{event}** · "
        f"{time} · "
        f"Actividad: {movement:.1f}% · "
        f"Zona: {zone}"
    )


# ============================================================
# DATOS TÉCNICOS
# ============================================================

with st.expander(
    "🔧 Ver datos técnicos"
):

    technical = df.sort_values(
        "fecha",
        ascending=False
    ).head(20).copy()


    technical["fecha"] = technical[
        "fecha"
    ].dt.strftime(
        "%Y-%m-%d %H:%M:%S"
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
            "zona"
        ]
    ]


    technical.columns = [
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
        "Zona"
    ]


    st.dataframe(
        technical,
        use_container_width=True,
        hide_index=True
    )


# ============================================================
# PIE
# ============================================================

st.caption(
    "🌿 TRAILSENSE · Actualización automática cada 10 segundos · "
    "ESP32 → MQTT → EMQX → EMQX Tables → Streamlit"
)
