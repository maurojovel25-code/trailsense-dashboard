import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from sqlalchemy import create_engine, text
from streamlit_autorefresh import st_autorefresh

# ============================================================
# CONFIGURACIÓN
# ============================================================

st.set_page_config(
    page_title="TRAILSENSE Dashboard",
    page_icon="🌿",
    layout="wide",
)

st_autorefresh(interval=10000, key="trailsense_refresh")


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

    # ========================================================
    # HORA DE GUATEMALA
    # ========================================================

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

    # ========================================================
    # CONVERTIR DATOS NUMÉRICOS
    # ========================================================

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

    # ========================================================
    # FILTRAR LECTURAS IMPOSIBLES
    #
    # No se elimina el dato de EMQX.
    # Solamente se evita utilizarlo en las gráficas.
    # ========================================================

    temperature_columns = [
        "temperatura_maxima",
        "temperatura_minima",
        "temperatura_ambiente",
    ]

    for col in temperature_columns:

        df.loc[
            (df[col] < -20) | (df[col] > 80),
            col
        ] = pd.NA

    return df.sort_values("fecha").reset_index(drop=True)


# ============================================================
# FUNCIONES DE INTERPRETACIÓN
# ============================================================

def actividad_termica(temperatura_detectada, temperatura_ambiente):

    if pd.isna(temperatura_detectada):
        return 0.0

    if pd.isna(temperatura_ambiente):
        return 0.0

    diferencia = (
        float(temperatura_detectada)
        - float(temperatura_ambiente)
    )

    if diferencia <= 0:
        return 0.0

    # 11 °C de diferencia = 100%
    porcentaje = (diferencia / 11) * 100

    return min(100, max(0, porcentaje))


def interpretar_temperatura(temperatura):

    if pd.isna(temperatura):
        return (
            "⚪ SIN LECTURA",
            "No existe una lectura térmica válida."
        )

    temperatura = float(temperatura)

    if temperatura < 25:

        return (
            "🔵 FUENTE TÉRMICA FRÍA",
            "Se detecta una temperatura considerablemente menor."
        )

    if temperatura < 30:

        return (
            "🟢 ACTIVIDAD TÉRMICA BAJA",
            "La temperatura está cercana o por debajo del ambiente."
        )

    if temperatura < 35:

        return (
            "🟢 ACTIVIDAD TÉRMICA LEVE",
            "Existe un cambio térmico pequeño."
        )

    if temperatura < 39:

        return (
            "🟡 ACTIVIDAD TÉRMICA SIGNIFICATIVA",
            "Se detecta una fuente térmica por encima del ambiente."
        )

    if temperatura <= 45:

        return (
            "🔴 FUENTE TÉRMICA INTENSA",
            "Se detecta una fuente térmica elevada. Puede corresponder a una persona, animal u objeto caliente."
        )

    return (
        "🔴 TEMPERATURA MUY ELEVADA",
        "La lectura supera el rango habitual y debe revisarse."
    )


def descripcion_actividad(porcentaje):

    if porcentaje < 10:
        return "Sin diferencia térmica relevante"

    if porcentaje < 40:
        return "Cambio térmico leve"

    if porcentaje < 75:
        return "Actividad térmica significativa"

    return "Actividad térmica intensa"


def numero(valor):

    if pd.isna(valor):
        return "—"

    return f"{float(valor):.1f}"


# ============================================================
# ENCABEZADO
# ============================================================

st.title("🌿 TRAILSENSE")

st.caption(
    "Monitoreo inteligente del entorno · "
    "ESP32 → MQTT → EMQX → EMQX Tables"
)


# ============================================================
# CARGAR DATOS
# ============================================================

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


# ============================================================
# DATOS PRINCIPALES
# ============================================================

temperatura_ambiente = latest["temperatura_ambiente"]

# La temperatura máxima representa la lectura térmica
# más alta detectada por el sensor.
temperatura_detectada = latest["temperatura_maxima"]

actividad = actividad_termica(
    temperatura_detectada,
    temperatura_ambiente
)

diferencia = None

if (
    pd.notna(temperatura_detectada)
    and pd.notna(temperatura_ambiente)
):

    diferencia = (
        float(temperatura_detectada)
        - float(temperatura_ambiente)
    )


estado_titulo, estado_descripcion = interpretar_temperatura(
    temperatura_detectada
)


# ============================================================
# MODO DE MONITOREO
# ============================================================

st.subheader("🎯 Modo de monitoreo")

modo = st.radio(
    "Modo",
    [
        "👤 Presencia / actividad",
        "🌱 Evaluación de terreno",
    ],
    horizontal=True,
    label_visibility="collapsed",
)


if modo == "🌱 Evaluación de terreno":

    st.info(
        "Modo de evaluación de terreno activado. "
        "TRAILSENSE prioriza los cambios térmicos y "
        "los sensores PT1, PT2 y PT máximo."
    )


# ============================================================
# ESTADO ACTUAL
# ============================================================

if actividad < 10:

    st.success(
        f"🟢 {estado_titulo}  \n"
        f"{estado_descripcion}"
    )

elif actividad < 40:

    st.warning(
        f"🟡 {estado_titulo}  \n"
        f"{estado_descripcion}"
    )

elif actividad < 75:

    st.warning(
        f"🟠 {estado_titulo}  \n"
        f"{estado_descripcion}"
    )

else:

    st.error(
        f"🔴 {estado_titulo}  \n"
        f"{estado_descripcion}"
    )


# ============================================================
# MÉTRICAS PRINCIPALES
# ============================================================

c1, c2, c3, c4 = st.columns(4)


c1.metric(
    "🌡️ Temperatura ambiente",
    f"{numero(temperatura_ambiente)} °C"
)


c2.metric(
    "🎯 Temperatura detectada",
    f"{numero(temperatura_detectada)} °C"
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


# ============================================================
# ¿QUÉ ESTÁ DETECTANDO?
# ============================================================

st.subheader(
    "🔎 ¿Qué está detectando TRAILSENSE?"
)


a1, a2, a3 = st.columns(3)


with a1:

    st.metric(
        "Temperatura detectada",
        f"{numero(temperatura_detectada)} °C"
    )


with a2:

    st.metric(
        "Temperatura ambiente",
        f"{numero(temperatura_ambiente)} °C"
    )


with a3:

    st.metric(
        "Diferencia térmica",
        (
            f"{diferencia:+.1f} °C"
            if diferencia is not None
            else "—"
        )
    )


if pd.isna(temperatura_detectada):

    st.info(
        "No existe una lectura térmica válida."
    )

elif temperatura_detectada < 25:

    st.info(
        "🔵 Se detecta una fuente térmica fría respecto "
        "al ambiente. Puede corresponder a agua, suelo, "
        "superficie u otro objeto frío."
    )

elif temperatura_detectada < 30:

    st.success(
        "🟢 La temperatura detectada está cercana al "
        "ambiente. No existe una diferencia térmica importante."
    )

elif temperatura_detectada < 35:

    st.success(
        "🟢 Existe un cambio térmico leve respecto al ambiente."
    )

elif temperatura_detectada < 39:

    st.warning(
        "🟡 Se detecta una fuente térmica por encima del ambiente."
    )

elif temperatura_detectada <= 45:

    st.error(
        "🔴 Se detecta una fuente térmica elevada. "
        "Puede corresponder a una persona, animal u objeto caliente."
    )

else:

    st.error(
        "🔴 La temperatura detectada es muy elevada. "
        "Se recomienda revisar el entorno y el sensor."
    )


# ============================================================
# NIVEL DE ACTIVIDAD
# ============================================================

st.subheader(
    "📊 Nivel de actividad térmica"
)


actividad_df = df[
    [
        "fecha",
        "temperatura_maxima",
        "temperatura_ambiente"
    ]
].copy()


actividad_df["actividad"] = actividad_df.apply(
    lambda fila: actividad_termica(
        fila["temperatura_maxima"],
        fila["temperatura_ambiente"]
    ),
    axis=1
)


fig_actividad = go.Figure()


fig_actividad.add_trace(
    go.Scatter(
        x=actividad_df["fecha"],
        y=actividad_df["actividad"],
        mode="lines",
        name="Actividad térmica",
        line=dict(width=2),
        fill="tozeroy",
    )
)


fig_actividad.update_layout(

    height=360,

    yaxis=dict(
        title="Actividad térmica (%)",
        range=[0, 100],
        ticksuffix="%"
    ),

    xaxis=dict(
        title="Hora"
    ),

    hovermode="x unified",

    margin=dict(
        l=10,
        r=10,
        t=20,
        b=10
    )
)


st.plotly_chart(
    fig_actividad,
    use_container_width=True
)


st.caption(
    "0–10% = sin actividad relevante · "
    "10–40% = cambio leve · "
    "40–75% = actividad significativa · "
    "75–100% = actividad térmica intensa"
)


# ============================================================
# COMPORTAMIENTO TÉRMICO
# ============================================================

st.subheader(
    "🌡️ Comportamiento térmico"
)


grafica_temp = df[
    [
        "fecha",
        "temperatura_ambiente",
        "temperatura_maxima"
    ]
].copy()


# Eliminar filas completamente inválidas
grafica_temp = grafica_temp[
    grafica_temp[
        [
            "temperatura_ambiente",
            "temperatura_maxima"
        ]
    ].notna().any(axis=1)
]


fig_temp = go.Figure()


fig_temp.add_trace(
    go.Scatter(
        x=grafica_temp["fecha"],
        y=grafica_temp["temperatura_ambiente"],
        mode="lines",
        name="Ambiente",
        line=dict(width=2),
    )
)


fig_temp.add_trace(
    go.Scatter(
        x=grafica_temp["fecha"],
        y=grafica_temp["temperatura_maxima"],
        mode="lines",
        name="Detectada",
        line=dict(width=2),
    )
)


fig_temp.update_layout(

    height=400,

    yaxis=dict(
        title="Temperatura (°C)",
        range=[15, 50]
    ),

    xaxis=dict(
        title="Hora"
    ),

    hovermode="x unified",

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


st.caption(
    "La línea de ambiente representa la temperatura general "
    "del entorno. La línea detectada representa la temperatura "
    "térmica más alta registrada."
)


# ============================================================
# SENSORES COMPLEMENTARIOS
# ============================================================

st.subheader(
    "🧪 Sensores complementarios"
)


s1, s2, s3 = st.columns(3)


s1.metric(
    "PT1",
    (
        f"{numero(latest['pt1'])} %"
        if pd.notna(latest["pt1"])
        else "—"
    )
)


s2.metric(
    "PT2",
    (
        f"{numero(latest['pt2'])} %"
        if pd.notna(latest["pt2"])
        else "—"
    )
)


s3.metric(
    "PT máximo",
    (
        f"{numero(latest['pt_max'])} %"
        if pd.notna(latest["pt_max"])
        else "—"
    )
)


if modo == "🌱 Evaluación de terreno":

    st.info(
        "🌱 Evaluación de terreno: PT1, PT2 y PT máximo "
        "pueden utilizarse como señales complementarias "
        "para analizar condiciones del suelo. "
        "El sistema no afirma automáticamente que exista "
        "lodo, fango o lluvia sin una condición validada."
    )


# ============================================================
# EVENTOS RECIENTES
# ============================================================

st.subheader(
    "🚨 Eventos recientes"
)


eventos = df.sort_values(
    "fecha",
    ascending=False
).head(12)


for _, fila in eventos.iterrows():

    temp = fila["temperatura_maxima"]
    ambiente = fila["temperatura_ambiente"]

    nivel = actividad_termica(
        temp,
        ambiente
    )

    descripcion = descripcion_actividad(
        nivel
    )

    hora = (
        fila["fecha"].strftime("%H:%M:%S")
        if pd.notna(fila["fecha"])
        else "--:--:--"
    )


    if nivel < 10:

        icono = "🟢"

    elif nivel < 40:

        icono = "🟡"

    elif nivel < 75:

        icono = "🟠"

    else:

        icono = "🔴"


    st.write(
        f"{icono} **{descripcion}** · "
        f"{hora} · "
        f"Temperatura detectada: {numero(temp)} °C · "
        f"Actividad: {nivel:.0f}%"
    )


# ============================================================
# DATOS TÉCNICOS
# ============================================================

with st.expander("🔧 Ver datos técnicos"):

    display_df = df.sort_values(
        "fecha",
        ascending=False
    ).head(20).copy()


    display_df["fecha"] = display_df[
        "fecha"
    ].dt.strftime(
        "%Y-%m-%d %H:%M:%S"
    )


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
        "Temp. detectada",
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
        hide_index=True
    )


# ============================================================
# PIE
# ============================================================

st.divider()

st.caption(
    "🌿 TRAILSENSE · Actualización automática cada 10 segundos · "
    "ESP32 → MQTT → EMQX → EMQX Tables → Streamlit · "
    "Hora local: Guatemala"
)
