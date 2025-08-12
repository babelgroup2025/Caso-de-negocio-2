
import streamlit as st
from fpdf import FPDF
from openai import OpenAI
import unicodedata
import json

st.image("logo_babel.jpeg", width=200)
st.title("Agente de Requerimientos - Babel (Calificación fija 5 preguntas)")
st.caption("Conversación con IA + PDF estructurado + Calificación automática con 5 preguntas (20/30/30/5/5).")

# ---- Utilidades ----
def sanitize_for_pdf(s: str) -> str:
    if not isinstance(s, str):
        s = str(s)
    s = s.replace("–", "-").replace("—", "-").replace("•", "-")
    s = s.replace("“", '"').replace("”", '"').replace("’", "'")
    s = unicodedata.normalize("NFKD", s)
    s = s.encode("latin-1", "ignore").decode("latin-1")
    return s

SECTIONS = [
    "Nombre del proyecto",
    "Objetivos de negocio",
    "Problema a resolver",
    "Solución esperada",
    "Usuario objetivo (target)",
    "Funcionalidades deseadas",
    "Expectativas",
    "Experiencia previa",
    "Forma de adjudicación",
    "Criterios de evaluación",
    "Fecha de lanzamiento estimada",
    "Presupuesto",
    "Notas generales"
]

# Preguntas fijas y pesos
PREGUNTAS = [
    "¿Tiene fecha planeada para iniciar proyecto?",
    "¿Cuenta con presupuesto?",
    "¿Es un proyecto para incrementar ventas o marketing?",
    "¿El proyecto resuelve un problema de prioridad 1, 2 o 3 dentro de tu empresa?",
    "¿Quién toma la decisión? ¿Hablamos con tomador de decisión?"
]
PESOS = [20, 30, 30, 5, 5]  # suman 100

system_prompt_content = """
Eres un asistente comercial que levanta un caso de negocio mediante conversación.
1) Haz preguntas naturales hasta cubrir TODAS las secciones requeridas.
2) Adapta las preguntas según el contexto y evita repetir información.
Responde en español.
"""

# ---------- API Key ----------
api_key = st.text_input("🔑 Ingresa tu API Key de OpenAI", type="password")
if not api_key:
    st.stop()
client = OpenAI(api_key=api_key)

# ---------- Chat ----------
if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "system", "content": system_prompt_content},
        {"role": "assistant", "content": "Hola, estoy aquí para ayudarte a construir tu caso de negocio. ¿Cómo se llama tu proyecto y de qué trata?"}
    ]

for msg in st.session_state.messages[1:]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

if prompt := st.chat_input("Escribe tu respuesta aquí..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        try:
            response = client.chat.completions.create(
                model="gpt-4o",
                messages=st.session_state.messages,
                temperature=0.7
            )
            reply = response.choices[0].message.content
            st.markdown(reply)
            st.session_state.messages.append({"role": "assistant", "content": reply})
        except Exception as e:
            st.error(f"Ocurrió un error al llamar a la API: {e}")

st.divider()
st.subheader("🧮 Calificación automática (≥ 70% = válida)")

def extract_structured_summary(messages):
    try:
        sys = {"role": "system", "content": "Extrae un resumen estructurado del caso de negocio, en formato JSON, con las claves exactas solicitadas."}
        user = {
            "role": "user",
            "content": (
                "Usa esta conversación para rellenar las siguientes claves. "
                "Devuelve SOLO JSON válido, sin texto adicional. Claves requeridas: "
                + ", ".join(SECTIONS)
                + ". Conversación (role:content):\n"
                + "\n".join([f"{m['role']}:{m['content']}" for m in messages if m['role'] in ['user','assistant']])
            )
        }
        comp = client.chat.completions.create(
            model="gpt-4o",
            response_format={"type": "json_object"},
            messages=[sys, user],
            temperature=0.0,
        )
        raw = comp.choices[0].message.content
        data = json.loads(raw)
        for key in SECTIONS:
            data.setdefault(key, "")
        return data
    except Exception as e:
        st.warning(f"No se pudo generar resumen estructurado automáticamente. Se usará el diálogo. Detalle: {e}")
        return {k: "" for k in SECTIONS}

def infer_answers_fixed(messages):
    """Pide a GPT que responda Sí/No a las 5 preguntas fijas, en JSON válido."""
    prompt = (
        "Con base en la conversación siguiente, responde con 'Sí' o 'No' "
        "a cada una de estas preguntas EXACTAS. Devuelve SOLO JSON válido, "
        "con las claves siendo las preguntas tal cual.\n\n"
        "CONVERSACIÓN:\n" +
        "\n".join([f"{m['role']}: {m['content']}" for m in messages if m['role'] in ['user','assistant']]) +
        "\n\nPREGUNTAS:\n" +
        "\n".join([f"- {q}" for q in PREGUNTAS])
    )
    comp = client.chat.completions.create(
        model="gpt-4o",
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": "Eres un asistente que devuelve SOLO JSON válido con 'Sí' o 'No'."},
            {"role": "user", "content": prompt}
        ],
        temperature=0.0,
    )
    respuestas = json.loads(comp.choices[0].message.content)
    # Normalizar valores
    norm = {}
    for q in PREGUNTAS:
        v = (respuestas.get(q, "No") or "No").strip().lower()
        norm[q] = "Sí" if v in ["si","sí","yes","true"] else "No"
    return norm

def score_fixed(respuestas):
    puntos = 0
    detalle = []
    for q, w in zip(PREGUNTAS, PESOS):
        got = respuestas.get(q, "No")
        pts = w if got == "Sí" else 0
        puntos += pts
        detalle.append((q, got, w, pts))
    porcentaje = puntos  # ya está en % por diseño (20+30+30+5+5)
    clasificacion = "VÁLIDA ✅" if porcentaje >= 70 else "NO CALIFICADA ⚠️"
    return puntos, porcentaje, clasificacion, detalle

# Ejecutar inferencia y mostrar métricas
try:
    respuestas = infer_answers_fixed(st.session_state.messages)
    puntos, porcentaje, clasificacion, detalle = score_fixed(respuestas)
    col1, col2, col3 = st.columns(3)
    col1.metric("Puntaje", f"{puntos} / 100")
    col2.metric("Porcentaje", f"{porcentaje:.2f}%")
    col3.metric("Clasificación", clasificacion)
    st.write("**Detalle de respuestas:**")
    for q, got, w, pts in detalle:
        st.write(f"- {q} → **{got}** (peso {w}%, pts {pts})")
except Exception as e:
    st.warning(f"No fue posible inferir respuestas aún. Interactúa un poco más con el bot. Detalle: {e}")

# ---------- Generación de PDF ----------
def build_pdf(data_dict, messages, puntos, porcentaje, clasificacion, detalle):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    try:
        pdf.image("logo_babel.jpeg", x=10, y=8, w=40)
    except Exception:
        pass
    pdf.ln(30)
    pdf.multi_cell(0, 10, sanitize_for_pdf("Caso de Negocio - Generado por Agente Babel\n\n"), align="L")

    # Secciones
    pdf.set_font("Arial", "B", 12)
    for section in SECTIONS:
        pdf.multi_cell(0, 8, sanitize_for_pdf(section))
        pdf.set_font("Arial", "", 12)
        content = sanitize_for_pdf(data_dict.get(section, "")) or "-"
        pdf.multi_cell(0, 8, content)
        pdf.ln(2)
        pdf.set_font("Arial", "B", 12)

    # Calificación
    pdf.ln(4)
    pdf.set_font("Arial", "B", 12)
    pdf.multi_cell(0, 8, sanitize_for_pdf("Calificación de la Oportunidad (5 preguntas)"))
    pdf.set_font("Arial", "", 12)
    resumen = f"Puntaje: {puntos} / 100\nPorcentaje: {porcentaje:.2f}%\nClasificación: {clasificacion}\n"
    pdf.multi_cell(0, 8, sanitize_for_pdf(resumen))
    for q, got, w, pts in detalle:
        line = f"- {q} → {got} (peso {w}%, pts {pts})"
        pdf.multi_cell(0, 8, sanitize_for_pdf(line))

    # Conversación (anexo)
    pdf.ln(4)
    pdf.set_font("Arial", "B", 12)
    pdf.multi_cell(0, 8, sanitize_for_pdf("Anexo: Conversación"))
    pdf.set_font("Arial", "", 12)
    for msg in messages:
        if msg["role"] in ["user", "assistant"]:
            role = "Cliente" if msg["role"] == "user" else "Asistente"
            content = sanitize_for_pdf(msg["content"])
            pdf.multi_cell(0, 8, f"{role}: {content}")
    return pdf

if st.button("📄 Generar PDF estructurado + calificación (5 preguntas)"):
    data = extract_structured_summary(st.session_state.messages)
    try:
        respuestas = infer_answers_fixed(st.session_state.messages)
        puntos, porcentaje, clasificacion, detalle = score_fixed(respuestas)
    except Exception:
        puntos, porcentaje, clasificacion, detalle = 0, 0, "NO CALIFICADA ⚠️", []
    pdf = build_pdf(data, st.session_state.messages, puntos, porcentaje, clasificacion, detalle)
    output_file = "caso_negocio_babel_5p_calificado.pdf"
    pdf.output(output_file)
    with open(output_file, "rb") as f:
        st.download_button("⬇️ Descargar PDF", f, file_name=output_file)
