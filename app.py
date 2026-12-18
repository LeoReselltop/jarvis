import json
import base64
import random
import datetime
import urllib.parse
from zoneinfo import ZoneInfo
import requests
import streamlit as st
import streamlit.components.v1 as components
from google import genai
from google.genai import types
from ddgs import DDGS

MODELLI = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3-flash-preview"]
FILE_MEMORIA = "memoria.json"

st.set_page_config(page_title="J.A.R.V.I.S.", page_icon="🔵", layout="wide")
st.markdown("<style>.stApp{background:radial-gradient(circle at top,#04202e,#01070c);}</style>",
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

LAT, LON = 45.27, 10.27  # Gottolengo
CODICI_METEO = {
    0: "SERENO", 1: "QUASI SERENO", 2: "POCO NUVOLOSO", 3: "COPERTO",
    45: "NEBBIA", 48: "NEBBIA", 51: "PIOGGERELLA", 53: "PIOGGERELLA",
    55: "PIOGGERELLA", 61: "PIOGGIA", 63: "PIOGGIA", 65: "PIOGGIA FORTE",
    71: "NEVE", 73: "NEVE", 75: "NEVE FORTE", 80: "ROVESCI", 81: "ROVESCI",
    82: "ROVESCI FORTI", 95: "TEMPORALE", 96: "TEMPORALE", 99: "TEMPORALE",
}

# Suggerimenti: ogni volta ne vengono mostrati alcuni diversi
SUGGERIMENTI = {
    "CERCA ONLINE": [
        "Cerca online le ultime notizie di oggi in Italia",
        "Cerca online le novità di oggi sull'intelligenza artificiale",
        "Cerca online cosa è successo oggi nel mondo dello sport",
        "Cerca online le novità di oggi su tecnologia e smartphone",
        "Cerca online una curiosità scientifica uscita di recente",
        "Cerca online gli eventi in programma questo fine settimana in Lombardia",
        "Cerca online le ultime novità su cinema e serie tv",
        "Cerca online le notizie di oggi su Brescia",
    ],
    "STUDIA": [
        "Spiegami come funziona un buco nero in modo semplice",
        "Spiegami la differenza tra virus e batteri",
        "Spiegami come funziona la blockchain come se avessi 12 anni",
        "Fammi un breve quiz di cultura generale con tre domande",
        "Spiegami cosa è successo durante la Rivoluzione francese",
        "Spiegami come funziona la fotosintesi in tre frasi",
        "Insegnami cinque parole nuove in inglese con esempi",
        "Spiegami come funziona un motore elettrico",
    ],
    "SCRIVI": [
        "Scrivi un messaggio gentile per rimandare un appuntamento",
        "Scrivi una breve email formale per chiedere informazioni su un corso",
        "Scrivi un messaggio di auguri di compleanno originale",
        "Scrivi una breve presentazione di me per un profilo online",
        "Scrivi una poesia breve sul mare d'inverno",
        "Scrivi un messaggio per ringraziare qualcuno che mi ha aiutato",
        "Scrivi tre idee per una storia breve di fantascienza",
        "Scrivi una lista di cose da portare per un weekend fuori",
    ],
    "TRADUCI": [
        "Come si dice buongiorno, come stai, in inglese, francese e spagnolo?",
        "Traduci in inglese: dove posso trovare una farmacia aperta?",
        "Come si dice grazie mille in cinque lingue diverse?",
        "Traduci in tedesco: vorrei prenotare un tavolo per due",
        "Insegnami a dire ti voglio bene in dieci lingue",
        "Traduci in spagnolo: quanto costa questo biglietto?",
    ],
}
FISSI = [
    ["🧠", "MEMORIA", "Cosa ricordi di me?"],
    ["🎨", "IMMAGINE", "Disegna un drago che vola su un lago al tramonto"],
    ["🌦", "METEO", "Che tempo farà domani a Gottolengo?"],
]
ICONE = {"CERCA ONLINE": "🔎", "STUDIA": "🎓", "SCRIVI": "✍️", "TRADUCI": "🌍"}

if "messaggi" not in st.session_state:
    st.session_state.messaggi = []
if "img_nuove" not in st.session_state:
    st.session_state.img_nuove = []
if "cmd" not in st.session_state:
    cmd = [list(f) for f in FISSI]
    for nome, frasi in SUGGERIMENTI.items():
        cmd.append([ICONE[nome], nome, random.choice(frasi)])
    st.session_state.cmd = cmd


@st.cache_data(ttl=900)
def meteo():
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": LAT, "longitude": LON,
                    "current": "temperature_2m,weather_code,wind_speed_10m",
                    "timezone": "Europe/Rome"},
            timeout=8,
        )
        c = r.json()["current"]
        return (f"{round(c['temperature_2m'])}°",
                CODICI_METEO.get(c["weather_code"], "VARIABILE"),
                f"{round(c['wind_speed_10m'])} KM/H")
    except Exception:
        return "--°", "NON DISPONIBILE", "--"


def carica_memoria():
    if TOKEN and REPO:
        r = requests.get(API, headers=HEAD, timeout=10)
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return json.loads(base64.b64decode(r.json()["content"]).decode("utf-8"))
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


def crea_immagine(descrizione_inglese: str) -> str:
    """Crea un'immagine su richiesta dell'utente. Passa una descrizione
    dettagliata IN INGLESE (soggetto, stile, luce, colori, inquadratura)."""
    p = urllib.parse.quote(descrizione_inglese[:600])
    st.session_state.img_nuove.append((p, random.randint(1, 999999)))
    return ("Immagine in preparazione: verrà mostrata all'utente. "
            "Rispondi solo con una frase breve.")


def mostra_immagine(p, seed):
    u1 = f"https://image.pollinations.ai/prompt/{p}?width=768&height=768&nologo=true&seed={seed}"
    u2 = f"https://gen.pollinations.ai/image/{p}?width=768&height=768&seed={seed}"
    components.html(f"""
<div id="b" style="font-family:Helvetica,Arial;color:#7fe9ff;font-size:14px">
Creo l'immagine, può servire qualche secondo...</div>
<img id="i" style="max-width:100%;border-radius:12px;border:1px solid #00d4ff;display:none">
<script>
var urls=[{json.dumps(u1)},{json.dumps(u2)}],k=0;
var i=document.getElementById('i'),b=document.getElementById('b');
function prova(){{
  if(k>=urls.length){{b.textContent='Servizio immagini non disponibile al momento.';return;}}
  i.src=urls[k++];
}}
i.onload=function(){{
  b.style.display='none';i.style.display='block';
  try{{window.frameElement.style.height=(i.offsetHeight+12)+'px';}}catch(e){{}}
}};
i.onerror=prova;prova();
</script>""", height=420)


def istruzioni():
    ora = datetime.datetime...
