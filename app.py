import json
import base64
import datetime
from zoneinfo import ZoneInfo
import requests
import streamlit as st
import streamlit.components.v1 as components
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
        "'signore'. Le tue risposte vengono lette ad alta voce: usa frasi "
        "brevi e naturali, senza elenchi, senza markdown, senza emoji. "
        "Usa cerca_web per notizie e dati aggiornati. Usa ricorda ogni volta "
        "che l'utente ti dice qualcosa di importante su di sé o un impegno. "
        "Usa dimentica se ti chiede di cancellare qualcosa.\n"
        f"Data e ora attuali (Italia): {ora}. Saluta in base all'orario.\n"
        f"Cose che ricordi dell'utente:\n{ricordi}"
    )


# ---------- Pulsante microfono e voce (vive nella pagina principale) ----------
JS_PAGINA = r"""
(function(){
  if (window.jarvisReady) return;
  window.jarvisReady = true;
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var ss = window.speechSynthesis;
  if (ss) { ss.getVoices(); }

  var btn = document.createElement('button');
  btn.id = 'jarvis-mic';
  btn.textContent = '🎙️';
  var off = 'rgba(0,40,60,.9)';
  btn.style.cssText = 'position:fixed;right:18px;bottom:100px;width:64px;height:64px;' +
    'border-radius:50%;border:2px solid #00d4ff;background:' + off + ';font-size:28px;' +
    'z-index:99999;box-shadow:0 0 18px #00d4ff;';
  document.body.appendChild(btn);

  window.jarvisSpeak = function(text){
    if (!ss) return;
    ss.cancel();
    var t = text.replace(/https?:\/\/\S+/g, '').replace(/[*_#`>~|]/g, '')
                .replace(/\s+/g, ' ').trim();
    var parti = t.match(/[^.!?]+[.!?]*/g) || [t];
    var voci = ss.getVoices().filter(function(v){
      return v.lang && v.lang.toLowerCase().indexOf('it') === 0;
    });
    var scelta = voci.filter(function(v){
      return /luca|cosimo/i.test(v.name);
    })[0] || voci[0];
    parti.forEach(function(p){
      var u = new SpeechSynthesisUtterance(p.trim());
      u.lang = 'it-IT';
      u.rate = 1.0;
      u.pitch = 0.9;
      if (scelta) u.voice = scelta;
      ss.speak(u);
    });
  };

  function invia(testo){
    var ta = document.querySelector('textarea[data-testid="stChatInputTextArea"]') ||
             document.querySelector('[data-testid="stChatInput"] textarea');
    if (!ta) return;
    var setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(ta, testo);
    ta.dispatchEvent(new Event('input', {bubbles: true}));
    setTimeout(function(){
      var b = document.querySelector('button[data-testid="stChatInputSubmitButton"]') ||
              document.querySelector('[data-testid="stChatInput"] button');
      if (b) b.click();
    }, 350);
  }

  btn.onclick = function(){
    if (ss) { ss.cancel(); ss.speak(new SpeechSynthesisUtterance(' ')); }
    if (!SR) { alert('Questo browser non supporta il microfono.'); return; }
    var r = new SR();
    r.lang = 'it-IT';
    r.interimResults = false;
    r.maxAlternatives = 1;
    btn.style.background = '#00d4ff';
    r.onresult = function(e){ invia(e.results[0][0].transcript); };
    r.onend = function(){ btn.style.background = off; };
    r.onerror = function(){ btn.style.background = off; };
    try { r.start(); } catch(err) { btn.style.background = off; }
  };
})();
"""

HUD_HTML = """
<style>
 body{margin:0;background:transparent;font-family:Helvetica,Arial,sans-serif;color:#7fe9ff;}
 .wrap{display:flex;align-items:center;justify-content:space-around;flex-wrap:wrap;gap:10px;}
 .panel{min-width:120px;font-size:12px;letter-spacing:2px;line-height:2;
        border-left:2px solid #00d4ff;padding-left:10px;text-shadow:0 0 8px #00d4ff;}
 .panel b{color:#fff;font-size:15px;}
 .reactor{position:relative;width:170px;height:170px;}
 .ring{position:absolute;border-radius:50%;border:3px solid transparent;}
 .r1{inset:0;border-top-color:#00d4ff;border-bottom-color:#00d4ff;animation:spin 6s linear infinite;}
 .r2{inset:14px;border-left-color:#5fe0ff;border-right-color:#5fe0ff;animation:spin 4s linear infinite reverse;}
 .r3{inset:28px;border:2px dashed rgba(0,212,255,.6);animation:spin 14s linear infinite;}
 .core{position:absolute;inset:55px;border-radius:50%;
       background:radial-gradient(circle,#fff 0%,#9ff 30%,#0aa 70%,transparent 73%);
       box-shadow:0 0 30px #00d4ff,0 0 60px #00d4ff;animation:pulse 2s ease-in-out infinite;}
 @keyframes spin{to{transform:rotate(360deg);}}
 @keyframes pulse{50%{box-shadow:0 0 50px #00d4ff,0 0 100px #00d4ff;transform:scale(1.08);}}
</style>
<div class="wrap">
  <div class="panel">ORA<br><b id="t">--</b><br>DATA<br><b id="d">--</b></div>
  <div class="reactor"><div class="ring r1"></div><div class="ring r2"></div>
    <div class="ring r3"></div><div class="core"></div></div>
  <div class="panel">SISTEMI<br><b>OPERATIVI</b><br>RETE<br><b id="n">--</b><br>
    MEMORIA<br><b>__N__ RICORDI</b></div>
</div>
<script>
function tick(){
  var n = new Date();
  document.getElementById('t').textContent = n.toLocaleTimeString('it-IT',
    {timeZone:'Europe/Rome',hour:'2-digit',minute:'2-digit',second:'2-digit'});
  document.getElementById('d').textContent = n.toLocaleDateString('it-IT',
    {timeZone:'Europe/Rome',weekday:'short',day:'2-digit',month:'short'}).toUpperCase();
  document.getElementById('n').textContent = navigator.onLine ? 'ONLINE' : 'OFFLINE';
}
setInterval(tick, 1000); tick();
try {
  var p = window.parent;
  if (!p.jarvisReady) {
    var s = p.document.createElement('script');
    s.textContent = __CODE__;
    p.document.head.appendChild(s);
  }
} catch(e) {}
</script>
"""

try:
    n_ricordi = len(carica_memoria())
except Exception:
    n_ricordi = "?"

components.html(
    HUD_HTML.replace("__N__", str(n_ricordi)).replace(
        "__CODE__", json.dumps(JS_PAGINA)
    ),
    height=300,
)

voce = st.toggle("🔊 Risposta a voce", value=True)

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
            if voce:
                testo_js = json.dumps(risposta).replace("</", "<\\/")
                components.html(
                    "<script>try{window.parent.jarvisSpeak("
                    + testo_js + ");}catch(e){}</script>",
                    height=0,
                )
        else:
            st.error(f"Non riesco a rispondere: {errore}")
