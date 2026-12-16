import json
import base64
import datetime
from zoneinfo import ZoneInfo
import requests
import streamlit as st
from google import genai
from google.genai import types
from ddgs import DDGS

MODELLI = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3-flash-preview"]
FILE_MEMORIA = "memoria.json"

st.set_page_config(page_title="J.A.R.V.I.S.", page_icon="🔵")
st.markdown("""
<style>
.stApp {background: radial-gradient(circle at top, #04202e, #01070c);}
h1 {color:#00d4ff; text-align:center; letter-spacing:8px;
    text-shadow:0 0 18px #00d4ff;}
.sub {text-align:center; color:#5fbcd3; margin-top:-15px;}
</style>
""", unsafe_allow_html=True)
st.markdown("<h1>J.A.R.V.I.S.</h1>", unsafe_allow_html=True)
st.markdown("<p class='sub'>Just A Rather Very Intelligent System</p>",
            unsafe_allow_html=True)

if "PASSWORD" in st.secrets:
    if st.text_input("Password", type="password") != st.secrets["PASSWORD"]:
        st.stop()

client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

TOKEN = st.secrets.get("GITHUB_TOKEN")
REPO = st.secrets.get("GITHUB_REPO")
API = f"https://api.github.com/repos/{REPO}/contents/{FILE_MEMORIA}"
HEAD = {"Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json"}


def carica_memoria():
    """Restituisce la lista dei ricordi. Se c'è un errore, lo segnala."""
    if TOKEN and REPO:
        r = requests.get(API, headers=HEAD, timeout=10)
        if r.status_code == 404:
            return []
        r.raise_for_status()
        testo = base64.b64decode(r.json()["content"]).decode("utf-8")
        return json.loads(testo)
    try:
        with open(FILE_MEMORIA, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def salva_memoria(memoria):
    testo = json.dumps(memoria, ensure_ascii=False)
    if TOKEN and REPO:
        r = requests.get(API, headers=HEAD, timeout=10)
        dati = {"message": "memoria",
                "content": base64.b64encode(testo.encode("utf-8")).decode()}
        if r.status_code == 200:
            dati["sha"] = r.json()["sha"]
        requests.put(API, headers=HEAD, json=dati, timeout=10).raise_for_status()
    else:
        with open(FILE_MEMORIA, "w", encoding="utf-8") as f:
            f.write(testo)


def ricorda(informazione: str) -> str:
    """Salva nella memoria permanente un'informazione importante
    sull'utente (preferenze, fatti, impegni, nomi, scadenze)."""
    try:
        memoria = carica_memoria()
        memoria.append(informazione)
        salva_memoria(memoria)
        return "Salvato in memoria."
    except Exception as e:
        return f"Salvataggio non riuscito: {e}"


def dimentica(parola_chiave: str) -> str:
    """Cancella dalla memoria i ricordi che contengono la parola chiave."""
    try:
        memoria = carica_memoria()
        nuova = [m for m in memoria if parola_chiave.lower() not in m.lower()]
        salva_memoria(nuova)
        return f"Cancellati {len(memoria) - len(nuova)} ricordi."
    except Exception as e:
        return f"Operazione non riuscita: {e}"


def cerca_web(query: str) -> str:
    """Cerca informazioni aggiornate su internet."""
    try:
        risultati = DDGS().text(query, max_results=5)
        return "\n\n".join(
            f"{r['title']}\n{r['body']}\n{r['href']}" for r in risultati
        )
    except Exception as e:
        return f"Ricerca non riuscita: {e}"


def istruzioni():
    ora = datetime.datetime.now(ZoneInfo("Europe/Rome")).strftime("%d/%m/%Y %H:%M")
    try:
        ricordi = "\n".join(f"- {r}" for r in carica_memoria()) or "Nessuno."
    except Exception:
        ricordi = "Memoria momentaneamente non raggiungibile."
    return (
        "Sei J.A.R.V.I.S., l'assistente personale di Iron Man. Rispondi in "
        "italiano, con tono elegante, spiritoso e conciso. Chiama l'utente "
        "'signore'. Usa cerca_web per notizie e dati aggiornati. Usa ricorda "
        "ogni volta che l'utente ti dice qualcosa di importante su di sé o "
        "un impegno. Usa dimentica se ti chiede di cancellare qualcosa.\n"
        f"Data e ora attuali (Italia): {ora}. Saluta in base all'orario.\n"
        f"Cose che ricordi dell'utente:\n{ricordi}"
    )


if "messaggi" not in st.session_state:
    st.session_state.messaggi = []

for m in st.session_state.messaggi:
    with st.chat_message(m["role"]):
        st.markdown(m["text"])

if prompt := st.chat_input("Agli ordini, signore..."):
    st.session_state.messaggi.append({"role": "user", "text": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    contenuti = [
        types.Content(
            role="user" if m["role"] == "user" else "model",
            parts=[types.Part(text=m["text"])],
        )
        for m in st.session_state.messaggi
    ]
    config = types.GenerateContentConfig(
        system_instruction=istruzioni(),
        tools=[cerca_web, ricorda, dimentica],
    )

    risposta, errore = None, None
    with st.chat_message("assistant"):
        with st.spinner("Elaboro..."):
            for modello in MODELLI:
                try:
                    r = client.models.generate_content(
                        model=modello, contents=contenuti, config=config
                    )
                    risposta = r.text
                    break
                except Exception as e:
                    errore = e
        if risposta:
            st.markdown(risposta)
            st.session_state.messaggi.append(
                {"role": "assistant", "text": risposta}
            )
        else:
            st.error(f"Non riesco a rispondere: {errore}")
