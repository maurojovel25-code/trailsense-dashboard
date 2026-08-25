import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import create_engine, text
from streamlit_autorefresh import st_autorefresh

# =========================================================
# CONFIGURACIÓN
# =========================================================

st.set_page_config(
    page_title="TRAILSENSE Dashboard",
    page_icon="🌿",
    layout="wide",
)

# Actualizar cada 10 segundos
st_autorefresh(interval=10000, key="trailsense_refresh")


# =========================================================
# CONEXIÓN A EMQX TABLES
# =========================================================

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

    # Timestamp de EMQX Tables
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


# =========================================================
# FUNCIONES DE INTERPRETACIÓN
# =========================================================

def numero(valor, defecto=0.0):

    try:

        if pd.isna(valor):
            return defecto

        return float(valor)

    except:

        return defecto


def calcular_actividad(temperatura):

    """
    Mapeo de temperatura detectada a actividad.

    <= 30 °C  = 0%
    30-41 °C  = 0-100%
    >= 41 °C  = 100%
    """

    if temperatura <= 30:

        return 0.0

    if temperatura >= 41:

        return 100.0

    actividad = (
        (temperatura - 30) / 11
    ) * 100

    return max(
        0,
        min(100, actividad)
    )


def interpretar_temperatura(temperatura):

    if temperatura < 25:

        return (
            "❄️ Objeto o superficie muy fría",
            "fria"
        )

    elif temperatura < 30:

        return (
            "🧊 Superficie u objeto frío",
            "fria"
        )

    elif temperatura < 33:

        return (
            "🟢 Sin detección térmica relevante",
            "normal"
        )

    elif temperatura < 37:

        return (
            "🟡 Actividad térmica moderada",
            "moderada"
        )

    elif temperatura < 40:

        return (
            "🟠 Actividad térmica alta",
            "alta"
        )

    else:

        return (
            "🔴 Fuente térmica intensa",
            "muy_alta"
        )


# =========================================================
# HEADER
# =========================================================

st.title("🌿 TRAILSENSE")

st.caption(
    "Monitoreo IoT en tiempo real · "
    "ESP32 → MQTT → EMQX → EMQX Tables"
)


# =========================================================
# CARGAR DATOS
# =========================================================

try:

    df = load_data()

except Exception:

    st.error(
        "No se pudo conectar con EMQX Tables."
    )

    st.info(
        "Revisa los Secrets de Streamlit: "
        "host, usuario, contraseña, base de datos y puerto 4002."
    )

    st.stop()


if df.empty:

    st.warning(
        "No hay datos almacenados todavía."
    )

    st.stop()


latest = df.iloc[-1]


# =========================================================
# MODO DE MONITOREO
# =========================================================

st.subheader("🎯 Modo de monitoreo")

modo = st.radio(
    "Selecciona el modo",
    [
        "👤 Presencia / actividad",
        "🌱 Evaluación de terreno",
    ],
    horizontal=True,
    label_visibility="collapsed",
)


# =========================================================
# DATOS ACTUALES
# =========================================================

temperatura_ambiente = numero(
    latest["temperatura_ambiente"]
)

temperatura_detectada = numero(
    latest["temperatura_maxima"]
)

temperatura_minima = numero(
    latest["temperatura_minima"]
)

actividad = calcular_actividad(
    temperatura_detectada
)


# =========================================================
# MODO PRESENCIA
# =========================================================

if modo == "👤 Presencia / actividad":

    interpretacion, nivel = interpretar_temperatura(
        temperatura_detectada
    )

    # -----------------------------------------------------
    # ESTADO PRINCIPAL
    # -----------------------------------------------------

    if actividad >= 70:

        st.error(
            f"🔴 ACTIVIDAD TÉRMICA ALTA\n\n"
            f"{interpretacion}"
        )

    elif actividad >= 30:

        st.warning(
            f"🟡 ACTIVIDAD TÉRMICA MODERADA\n\n"
            f"{interpretacion}"
        )

    elif temperatura_detectada < 30:

        st.info(
            f"{interpretacion}\n\n"
            f"La lectura está por debajo del rango "
            f"de actividad térmica."
        )

    else:

        st.success(
            f"🟢 ACTIVIDAD TÉRMICA BAJA\n\n"
            f"{interpretacion}"
        )


    # -----------------------------------------------------
    # MÉTRICAS
    # -----------------------------------------------------

    c1, c2, c3, c4 = st.columns(4)


    c1.metric(
        "🌡️ Temperatura ambiente",
        f"{temperatura_ambiente:.1f} °C"
    )


    c2.metric(
        "🎯 Temperatura detectada",
        f"{temperatura_detectada:.1f} °C"
    )


    c3.metric(
        "📊 Nivel de actividad",
        f"{actividad:.0f}%"
    )


    c4.metric(
        "📦 Último paquete",
        (
            int(latest["id_paquete"])
            if pd.notna(latest["id_paquete"])
            else "—"
        )
    )


    st.divider()


    # =====================================================
    # INTERPRETACIÓN
    # =====================================================

    st.subheader(
        "🔎 ¿Qué está detectando TRAILSENSE?"
    )


    a, b, c = st.columns(3)


    a.metric(
        "Temperatura detectada",
        f"{temperatura_detectada:.1f} °C"
    )


    b.metric(
        "Temperatura ambiente",
        f"{temperatura_ambiente:.1f} °C"
    )


    c.metric(
        "Diferencia térmica",
        f"{temperatura_detectada - temperatura_ambiente:+.1f} °C"
    )


    st.info(
        "La temperatura detectada representa la lectura "
        "térmica más alta registrada por el sistema. "
        "Una temperatura elevada puede corresponder a "
        "una persona, animal u otro objeto caliente."
    )


    # =====================================================
    # NIVEL DE ACTIVIDAD
    # =====================================================

    st.subheader(
        "📈 Nivel de actividad térmica"
    )


    actividad_df = df[
        [
            "fecha",
            "temperatura_maxima"
        ]
    ].copy()


    actividad_df["actividad"] = (
        actividad_df[
            "temperatura_maxima"
        ]
        .apply(calcular_actividad)
    )


    fig = px.line(
        actividad_df,
        x="fecha",
        y="actividad",
        labels={
            "fecha": "Hora",
            "actividad": "Nivel de actividad (%)"
        }
    )


    fig.update_yaxes(
        range=[0, 100]
    )


    fig.update_layout(
        hovermode="x unified",
        xaxis_title="",
        yaxis_title="Actividad (%)",
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10
        )
    )


    st.plotly_chart(
        fig,
        use_container_width=True
    )


    # =====================================================
    # TEMPERATURAS
    # =====================================================

    st.subheader(
        "🌡️ Comportamiento térmico"
    )


    temperatura_df = df[
        [
            "fecha",
            "temperatura_ambiente",
            "temperatura_maxima",
            "temperatura_minima"
        ]
    ].copy()


    temperatura_df = temperatura_df.rename(
        columns={
            "temperatura_ambiente":
                "Ambiente",

            "temperatura_maxima":
                "Detectada",

            "temperatura_minima":
                "Mínima",
        }
    )


    fig2 = px.line(
        temperatura_df,
        x="fecha",
        y=[
            "Ambiente",
            "Detectada",
            "Mínima"
        ],
        labels={
            "fecha": "Hora",
            "value": "Temperatura (°C)",
            "variable": "Medición"
        }
    )


    fig2.update_layout(
        hovermode="x unified",
        xaxis_title="",
        yaxis_title="Temperatura (°C)",
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10
        )
    )


    st.plotly_chart(
        fig2,
        use_container_width=True
    )


    # =====================================================
    # DETECCIÓN DE FRÍO
    # =====================================================

    if temperatura_detectada < 30:

        st.info(
            f"❄️ Lectura térmica fría: "
            f"{temperatura_detectada:.1f} °C.\n\n"
            "El sistema está observando una superficie "
            "u objeto con temperatura inferior al rango "
            "normal de actividad térmica."
        )


# =========================================================
# MODO TERRENO
# =========================================================

else:

    st.subheader(
        "🌱 Evaluación del terreno"
    )


    pt1 = numero(
        latest["pt1"]
    )

    pt2 = numero(
        latest["pt2"]
    )

    ptmax = numero(
        latest["pt_max"]
    )


    # -----------------------------------------------------
    # ÍNDICE EXPERIMENTAL
    # -----------------------------------------------------

    indice = 0

    razones = []


    if temperatura_ambiente >= 35:

        indice += 25

        razones.append(
            "🌡️ Temperatura ambiental elevada."
        )

    elif temperatura_ambiente >= 32:

        indice += 10

        razones.append(
            "🌡️ Temperatura ambiental por encima "
            "del rango habitual."
        )


    diferencia_pt = abs(
        pt1 - pt2
    )


    if diferencia_pt >= 40:

        indice += 40

        razones.append(
            "📊 Diferencia importante entre PT1 y PT2."
        )

    elif diferencia_pt >= 20:

        indice += 20

        razones.append(
            "📊 Variación entre PT1 y PT2."
        )


    if len(df) >= 10:

        recientes = df.tail(10)


        promedio_temp = (
            recientes[
                "temperatura_ambiente"
            ].mean()
        )


        promedio_pt = (
            recientes[
                "pt_max"
            ].mean()
        )


        if pd.notna(promedio_temp):

            if abs(
                temperatura_ambiente -
                promedio_temp
            ) >= 3:

                indice += 15

                razones.append(
                    "📈 Cambio reciente de temperatura."
                )


        if pd.notna(promedio_pt):

            if abs(
                ptmax -
                promedio_pt
            ) >= 20:

                indice += 20

                razones.append(
                    "📈 Cambio reciente en PT máximo."
                )


    indice = min(
        indice,
        100
    )


    # -----------------------------------------------------
    # RESULTADO
    # -----------------------------------------------------

    if indice >= 70:

        st.error(
            f"🔴 POSIBLE ANOMALÍA · "
            f"Índice {indice}/100"
        )

    elif indice >= 40:

        st.warning(
            f"🟡 REVISAR CONDICIONES · "
            f"Índice {indice}/100"
        )

    else:

        st.success(
            f"🟢 CONDICIONES ESTABLES · "
            f"Índice {indice}/100"
        )


    # -----------------------------------------------------
    # SENSORES
    # -----------------------------------------------------

    c1, c2, c3, c4 = st.columns(4)


    c1.metric(
        "🌡️ Temperatura ambiente",
        f"{temperatura_ambiente:.1f} °C"
    )


    c2.metric(
        "PT1",
        f"{pt1:.1f}"
    )


    c3.metric(
        "PT2",
        f"{pt2:.1f}"
    )


    c4.metric(
        "PT máximo",
        f"{ptmax:.1f}"
    )


    # -----------------------------------------------------
    # INDICADORES
    # -----------------------------------------------------

    st.subheader(
        "🔎 Indicadores observados"
    )


    if razones:

        for razon in razones:

            st.info(razon)

    else:

        st.success(
            "No se detectaron cambios relevantes."
        )


    st.warning(
        "La evaluación de terreno es experimental. "
        "Los sensores actuales permiten detectar "
        "cambios en las condiciones, pero no permiten "
        "afirmar directamente que existe lodo, fango "
        "o lluvia sin una calibración específica."
    )


    # -----------------------------------------------------
    # GRÁFICA PT
    # -----------------------------------------------------

    pt_df = df[
        [
            "fecha",
            "pt1",
            "pt2",
            "pt_max"
        ]
    ].copy()


    fig3 = px.line(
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


    fig3.update_layout(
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
        fig3,
        use_container_width=True
    )


# =========================================================
# EVENTOS RECIENTES
# =========================================================

st.divider()

st.subheader(
    "🚨 Eventos recientes"
)


recientes = (
    df
    .sort_values(
        "fecha",
        ascending=False
    )
    .head(12)
)


for _, row in recientes.iterrows():

    temperatura = numero(
        row["temperatura_maxima"]
    )


    actividad_evento = calcular_actividad(
        temperatura
    )


    if actividad_evento >= 70:

        icono = "🔴"
        evento = "Actividad térmica alta"

    elif actividad_evento >= 30:

        icono = "🟡"
        evento = "Actividad térmica moderada"

    elif temperatura < 30:

        icono = "❄️"
        evento = "Lectura térmica fría"

    else:

        icono = "🟢"
        evento = "Actividad térmica baja"


    if pd.notna(row["fecha"]):

        hora = row["fecha"].strftime(
            "%H:%M:%S"
        )

    else:

        hora = "--:--:--"


    st.write(
        f"{icono} **{evento}** · "
        f"{hora} · "
        f"Temperatura detectada: "
        f"{temperatura:.1f} °C · "
        f"Actividad: "
        f"{actividad_evento:.0f}%"
    )


# =========================================================
# DATOS TÉCNICOS
# =========================================================

with st.expander(
    "🔧 Ver datos técnicos"
):

    datos = (
        df
        .sort_values(
            "fecha",
            ascending=False
        )
        .head(20)
        .copy()
    )


    datos["fecha"] = (
        datos["fecha"]
        .dt.strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    )


    datos = datos[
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


    datos.columns = [
        "Fecha",
        "Paquete",
        "Temp. ambiente",
        "Temp. detectada",
        "Temp. mínima",
        "PT1",
        "PT2",
        "PT max",
        "Movimiento original",
        "Estado",
        "Zona",
    ]


    st.dataframe(
        datos,
        use_container_width=True,
        hide_index=True
    )


# =========================================================
# FOOTER
# =========================================================

st.caption(
    "🌿 TRAILSENSE · Actualización automática cada 10 segundos · "
    "ESP32 → MQTT → EMQX → EMQX Tables → Streamlit"
)
