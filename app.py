import streamlit as st
import pandas as pd
import google.generativeai as genai
import altair as alt
from google.cloud import bigquery 
from google.oauth2 import service_account
import re
import os
import json

# --- CONFIGURACIÓN DE PÁGINA Y API ---

st.set_page_config(
    page_title="Data Player UCAB",
    page_icon="🚀",
    layout="wide"
)

# Configurar la API de Gemini (Ajustado para HF)
try:
    api_key = None
    if "gemini" in st.secrets:
        # Método 1: Streamlit Cloud
        api_key = st.secrets["gemini"]["api_key"]
    else:
        # Método 2: Hugging Face (leer desde variable de entorno)
        api_key = os.environ.get("GEMINI_API_KEY")

    if api_key:
        genai.configure(api_key=api_key)
    else:
        st.error("No se encontró la GEMINI_API_KEY en los secretos.")

except Exception as e:
    st.error(f"Error configurando la API de Gemini: {e}")

# DEFINIR EL NOMBRE DE TU TABLA
TABLE_ID = "`datavikua.ucab_us.big_table_estudiantes`" 

# --- CSS PERSONALIZADO (Sin cambios) ---
def inject_custom_css():
    st.markdown("""
        <style>
            /* ... (Tu CSS de fondo blanco y botones va aquí) ... */
            body { background-color: #FFFFFF; }
            .css-1d391kg { display: none; }
            .stButton > button {
                width: 100%; border-radius: 20px; border: 1px solid #28a745;
                background-color: #28a745; color: white; font-weight: bold;
            }
            .stButton > button:hover {
                background-color: #218838; border-color: #1e7e34; color: white;
            }
            .stTextInput > div > div > input, .stSelectbox > div > div {
                border-radius: 20px; background-color: #f0f2f5;
            }
            .stMetric { text-align: center; }
        </style>
    """, unsafe_allow_html=True)

# --- CLIENTE DE BIGQUERY (Tu código funcional) ---
# --- CLIENTE DE BIGQUERY (Ajustado para HF) ---
def get_bq_client():
    """
    Retorna un cliente de BigQuery.
    Lee desde st.secrets (Streamlit Cloud) o os.environ (Hugging Face).
    """
    creds_info = None
    if "connections" in st.secrets:
        # Método 1: Streamlit Cloud
        creds_info = st.secrets["connections"]["bigquery"]
    else:
        # Método 2: Hugging Face (leer desde variable de entorno)
        creds_json_string = os.environ.get("GCP_CREDENTIALS_JSON")
        if creds_json_string:
            try:
                creds_info = json.loads(creds_json_string)
            except json.JSONDecodeError:
                st.error("Error al decodificar las credenciales de GCP desde los secretos.")
                return None
        else:
            st.error("No se encontraron las credenciales de GCP (GCP_CREDENTIALS_JSON) en los secretos.")
            return None

    if creds_info:
        credentials = service_account.Credentials.from_service_account_info(creds_info)
        client = bigquery.Client(credentials=credentials, project=credentials.project_id)
        return client
    
    st.error("No se pudo configurar el cliente de BigQuery.")
    return None

# --- FUNCIONES DE CARGA DE DATOS (Sin cambios) ---

@st.cache_data(ttl=3600) 
def load_carreras():
    """Consulta BigQuery y devuelve todas las carreras únicas."""
    try:
        client = get_bq_client() 
        query = f"""
            SELECT DISTINCT CARRERA_ESTUDIANTE 
            FROM {TABLE_ID} 
            WHERE CARRERA_ESTUDIANTE IS NOT NULL
            ORDER BY CARRERA_ESTUDIANTE
        """
        df = client.query(query).to_dataframe() 
        return df['CARRERA_ESTUDIANTE'].tolist()
    except Exception as e:
        st.error(f"Error cargando lista de carreras: {e}")
        return []

# --- FUNCIÓN DEL AGENTE DE IA (¡CORREGIDA!) ---
def generar_arbol_vocacional(student_name, carrera, df_notas):
    df_notas_prompt = df_notas.copy()
    df_notas_prompt['NOTA_NUMERICA'] = df_notas_prompt['NOTA_NUMERICA'].astype(str)
    
    resumen_notas = "\n".join(
        [f"- Materia: {row['NOMBRE_MATERIA']}, Nota: {row['NOTA_NUMERICA']}, Créditos: {row['CREDITOS']}" 
         for index, row in df_notas_prompt.iterrows()]
    )
    
    # --- PROMPT (Sin cambios) ---
    prompt = f"""
    Tú eres "UCAB-Advisor", un experto en orientación vocacional y head-hunting.
    Tu tarea es analizar el perfil de un estudiante y generar un árbol de proyección vocacional.

    REGLAS ESTRICTAS DE FORMATO:
    1.  Tu respuesta DEBE ser SÓLO un string en formato DOT (Graphviz).
    2.  El gráfico debe ser de arriba hacia abajo (rankdir="TB").
    3.  Usa nodos con forma de caja (shape=box, style="filled,rounded", fillcolor="#E8F0FE", color="#004A99", fontname="Arial").
    4.  El nodo raíz (Nivel 0) debe ser el nombre del estudiante, con un color diferente (fillcolor="#FFC300", shape=circle, width=1.5).

    TAREA DE ANÁLISIS:
    Analiza el perfil del estudiante basado en sus notas (convertidas a número) y su carrera.
    Un 10.0 se considera aprobado.

    1.  **Nivel 1 (Salida Laboral):** Identifica 2-3 puestos iniciales basado en sus mejores notas.
    2.  **Nivel 2 y 3 (Evolución):** Muestra las etapas de evolución para cada puesto.
    3.  **Etiquetas (Contexto):** En las flechas, justifica la recomendación (ej. label="Excelentes notas en Programación").

    PERFIL DEL ESTUDIANTE:
    - Nombre: {student_name}
    - Carrera: {carrera}
    - Historial de Notas (con notas numéricas):
    {resumen_notas}

    REGLA FINAL Y MÁS IMPORTANTE:
    Envuelve tu respuesta DOT COMPLETA, y solo la respuesta DOT, entre las etiquetas <DOT_GRAPH> y </DOT_GRAPH>.
    NO incluyas explicaciones, saludos, contexto, o markdown como "```dot".
    
    EJEMPLO DE RESPUESTA CORRECTA:
    <DOT_GRAPH>
    digraph G {{
        rankdir="TB";
        "Estudiante" -> "Puesto";
    }}
    </DOT_GRAPH>
    """

    try:
        # (Usando tu modelo funcional)
        model = genai.GenerativeModel('gemini-2.5-pro')
        response = model.generate_content(prompt)
        
        # --- LÓGICA DE PARSEO ROBUSTA (con Regex) ---
        raw_text = response.text
        
        # Buscamos el contenido entre las etiquetas <DOT_GRAPH> y </DOT_GRAPH>
        match = re.search(r"<DOT_GRAPH>(.*)</DOT_GRAPH>", raw_text, re.DOTALL)
        
        # 3. Validar y extraer
        if match:
            # Extraemos el grupo 1 (el contenido dentro de los paréntesis)
            dot_string = match.group(1).strip() # .strip() quita espacios en blanco al inicio/final
            
            # --- ¡AQUÍ ESTÁ LA CORRECCIÓN! ---
            # La validación ahora es mucho más flexible.
            if dot_string.startswith("digraph"): # Acepta "digraph G", "digraph VocationalTree", etc.
                return dot_string
            else:
                st.warning("La IA generó etiquetas DOT_GRAPH, pero el contenido no parece un grafo DOT válido.")
                print(f"Contenido de DOT_GRAPH (fallido): {dot_string}")
                return "digraph G {{ error [label=\"Error: Contenido de IA inválido dentro de las etiquetas.\"]; }}"
        else:
            # Si no encontramos las etiquetas <DOT_GRAPH>
            st.warning("La IA generó una respuesta, pero no se pudo encontrar un grafo envuelto en <DOT_GRAPH>.")
            print(f"Respuesta de la IA (fallida): {raw_text}") 
            return "digraph G {{ error [label=\"Error: La IA no generó la estructura de respuesta esperada. Revisa la terminal.\"]; }}"

    except Exception as e:
        st.error(f"Error al llamar a la API de Gemini: {e}")
        print(f"Error detallado de API Gemini: {e}") 
        return "digraph G {{ error [label=\"Error en la API de IA. Revisa la terminal.\"]; }}"


# --- FUNCIÓN DASHBOARD (Sin cambios) ---
# --- FUNCIÓN DASHBOARD (¡CORREGIDA!) ---
def draw_bottom_dashboard(df_student_notas, student_name, avg_carrera):
    st.divider()
    col1, col2, col3 = st.columns([1.5, 2, 2])
    
    with col1:
        # --- ¡AQUÍ ESTÁ LA CORRECCIÓN! ---
        # Quitamos los [ ] y ( ) de la URL
        st.image("https://via.placeholder.com/150", width=120, caption=student_name)

    with col2:
        df_valid_notas = df_student_notas[df_student_notas['NOTA_NUMERICA'] > 0]
        # Evitar error si no hay notas válidas
        promedio_estudiante = df_valid_notas['NOTA_NUMERICA'].mean() if not df_valid_notas.empty else 0.0
        
        creditos_aprobados = df_student_notas[df_student_notas['NOTA_NUMERICA'] >= 10]['CREDITOS'].sum()
        st.subheader("Tu Rendimiento")
        met_col1, met_col2 = st.columns(2)
        with met_col1:
            st.metric(label="Tu Promedio", value=f"{promedio_estudiante:.2f}")
            st.metric(label="Promedio de la Carrera", value=f"{avg_carrera:.2f}")
        with met_col2:
            st.metric(label="Créditos Aprobados", value=f"{int(creditos_aprobados)}")
            st.metric(label="Materias Cursadas", value=f"{len(df_student_notas)}")
    with col3:
        st.subheader("Distribución de Materias")
        df_tipo_materia = df_student_notas.groupby('TIPO_MATERIA').size().reset_index(name='count')
        
        if not df_tipo_materia.empty:
            base = alt.Chart(df_tipo_materia).encode(theta=alt.Theta("count", stack=True))
            pie = base.mark_arc(outerRadius=120, innerRadius=80).encode(
                color=alt.Color("TIPO_MATERIA", title="Tipo de Materia"),
                order=alt.Order("count", sort="descending"),
                tooltip=["TIPO_MATERIA", "count"]
            )
            text = pie.mark_text(radius=140).encode(
                text=alt.Text("count", format=".0f"),
                order=alt.Order("count", sort="descending"),
                color=alt.value("black")
            )
            st.altair_chart(pie + text, use_container_width=True)
        else:
            st.caption("No hay datos de tipos de materia para mostrar.")

# --- ESTRUCTURA PRINCIPAL DE LA APP (Sin cambios) ---

inject_custom_css()
st.title("Data Player Vocacional 🚀")

# Inputs del Header
lista_carreras = load_carreras() 
header_cols = st.columns([2, 3, 1])
with header_cols[0]:
    student_id = st.text_input("Cédula de Identidad")
with header_cols[1]:
    carrera = st.selectbox("Carrera", lista_carreras)
with header_cols[2]:
    st.write("") 
    st.write("") 
    submit_button = st.button("¡Comencemos!")

# Lógica principal de la app
if submit_button:
    if not student_id or not carrera:
        st.error("Por favor, completa Cédula y Carrera.")
    else:
        try:
            client = get_bq_client()
            
            # --- QUERY 1: DATOS DEL ESTUDIANTE ---
            query_student = f"""
                SELECT 
                    NOMBRE_LEGAL, NOMBRE_MATERIA, TIPO_MATERIA, CREDITOS,
                    SAFE_CAST(NOTA_FINAL_MATERIA AS FLOAT64) as NOTA_NUMERICA
                FROM {TABLE_ID}
                WHERE 
                    CEDULA_ESTUDIANTE = '{student_id}' AND CARRERA_ESTUDIANTE = '{carrera}'
                ORDER BY NOMBRE_MATERIA
            """
            
            # --- QUERY 2: DATOS DE LA CARRERA (Ranking) ---
            query_carrera = f"""
                SELECT 
                    AVG(SAFE_CAST(NOTA_FINAL_MATERIA AS FLOAT64)) as PROMEDIO_CARRERA
                FROM {TABLE_ID}
                WHERE 
                    CARRERA_ESTUDIANTE = '{carrera}'
                    AND SAFE_CAST(NOTA_FINAL_MATERIA AS FLOAT64) > 0
            """
            
            with st.spinner("Conectando a BigQuery y extrayendo tu perfil..."):
                df_notas = client.query(query_student).to_dataframe()
                avg_carrera_result = client.query(query_carrera).to_dataframe()
            
            if df_notas.empty:
                st.error("No se encontraron datos para los criterios seleccionados...")
            else:
                student_name = df_notas['NOMBRE_LEGAL'].iloc[0]
                avg_carrera = avg_carrera_result['PROMEDIO_CARRERA'].iloc[0]
                
                # --- Generar Árbol de IA ---
                with st.spinner(f"Analizando perfil de {student_name} y generando árbol..."):
                    dot_string = generar_arbol_vocacional(student_name, carrera, df_notas)
                    st.header("Tu Árbol de Evolución Profesional")
                    
                    # --- ¡AQUÍ ESTÁ LA CORRECCIÓN 2! ---
                    # Cambiamos use_container_width=True por width='stretch'
                    st.graphviz_chart(dot_string, width='stretch')
                
                # --- Dibujar Dashboard Inferior ---
                draw_bottom_dashboard(df_notas, student_name, avg_carrera)

        except Exception as e:
            st.error(f"Ocurrió un error general al procesar la solicitud:")
            st.exception(e)