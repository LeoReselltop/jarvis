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
from strumenti import STRUMENTI, elenca_impegni

# Il primo e' il piu' capace; se non risponde, Jarvis prova il successivo
MODELLI = ["gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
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
HEAD = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"}

LAT, LON = 45.27, 10.27  # Gottolengo
CODICI = {0: "SERENO", 1: "QUASI SERENO", 2: "POCO NUVOLOSO", 3: "COPERTO",
          45: "NEBBIA", 48: "NEBBIA", 51: "PIOGGERELLA", 53: "PIOGGERELLA",
          55: "PIOGGERELLA", 61: "PIOGGIA", 63: "PIOGGIA", 65: "PIOGGIA FORTE",
          71: "NEVE", 73: "NEVE", 75: "NEVE FORTE", 80: "ROVESCI", 81: "ROVESCI",
          82: "ROVESCI FORTI", 95: "TEMPORALE", 96: "TEMPORALE", 99: "TEMPORALE"}
GIORNI_IT = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]

IDEE = {
    "CERCA ONLINE": ["Cerca online le novità di oggi sull'intelligenza artificiale",
        "Cerca online cosa è successo oggi nello sport",
        "Cerca online una curiosità scientifica uscita di recente",
        "Cerca online gli eventi di questo weekend in Lombardia",
        "Cerca online le novità su cinema e serie tv"],
    "NOTIZIE": ["Dammi le ultime notizie dall'Italia",
        "Dammi le ultime notizie dal mondo",
        "Dammi le ultime notizie di sport",
        "Dammi le ultime notizie di tecnologia",
        "Dammi le ultime notizie di economia"],
    "STUDIA": ["Spiegami come funziona un buco nero in modo semplice",
        "Spiegami la differenza tra virus e batteri",
        "Fammi un breve quiz di cultura generale con tre domande",
        "Spiegami cos'è l'inflazione con un esempio",
        "Insegnami cinque parole nuove in inglese con esempi",
        "Spiegami come funziona un motore elettrico"],
    "SCRIVI": ["Scrivi un messaggio gentile per rimandare un appuntamento",
        "Scrivi un messaggio di auguri di compleanno originale",
        "Scrivi una poesia breve sul mare d'inverno",
        "Scrivi tre idee per una storia di fantascienza",
        "Scrivi una breve email per chiedere informazioni su un corso"],
    "TRADUCI": ["Come si dice buongiorno, come stai, in inglese, francese e spagnolo?",
        "Traduci in inglese: dove posso trovare una farmacia aperta?",
        "Come si dice grazie mille in cinque lingue?",
        "Traduci in tedesco: vorrei prenotare un tavolo per due"],
    "IMMAGINE": ["Disegna un drago che vola su un lago al tramonto",
        "Disegna una città futuristica di notte con luci azzurre",
        "Disegna un gatto astronauta sulla luna",
        "Disegna una foresta magica con lucciole luminose"],
}
ICONE = {"CERCA ONLINE": "🔎", "NOTIZIE": "📰", "STUDIA": "🎓", "SCRIVI": "✍️",
         "TRADUCI": "🌍", "IMMAGINE": "🎨"}

ss_ = st.session_state
if "messaggi" not in ss_:
    ss_.messaggi = []
if "img_nuove" not in ss_:
    ss_.img_nuove = []
if "cont_prev" not in ss_:
    ss_.cont_prev = None
if "cmd" not in ss_:
    cmd = [["🧠", "MEMORIA", "Cosa ricordi di me?"],
           ["🌦", "METEO", "Che tempo farà domani a Gottolengo?"],
           ["📅", "AGENDA", "Cosa ho in agenda nei prossimi giorni?"]]
    for nome, frasi in IDEE.items():
        cmd.append([ICONE[nome], nome, random.choice(frasi)])
    ss_.cmd = cmd


@st.cache_data(ttl=900)
def meteo():
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast",
            params={"latitude": LAT, "longitude": LON,
                    "current": "temperature_2m,weather_code,wind_speed_10m",
                    "timezone": "Europe/Rome"}, timeout=8)
        c = r.json()["current"]
        return (f"{round(c['temperature_2m'])}°",
                CODICI.get(c["weather_code"], "VARIABILE"),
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
    sull'utente (preferenze, fatti, nomi). Per impegni con data usa l'agenda."""
    try:
        m = carica_memoria()
        m.append(informazione)
        salva_memoria(m)
        return "Salvato in memoria."
    except Exception as e:
        return f"Salvataggio non riuscito: {e}"


def dimentica(parola_chiave: str) -> str:
    """Cancella dalla memoria i ricordi che contengono la parola chiave."""
    try:
        m = carica_memoria()
        nuova = [x for x in m if parola_chiave.lower() not in x.lower()]
        salva_memoria(nuova)
        return f"Cancellati {len(m) - len(nuova)} ricordi."
    except Exception as e:
        return f"Operazione non riuscita: {e}"


def cerca_web(query: str) -> str:
    """Cerca informazioni aggiornate su internet."""
    try:
        ris = DDGS().text(query, max_results=5)
        return "\n\n".join(f"{r['title']}\n{r['body']}\n{r['href']}" for r in ris)
    except Exception as e:
        return f"Ricerca non riuscita: {e}"


def crea_immagine(descrizione_inglese: str) -> str:
    """Crea un'immagine su richiesta dell'utente. Passa una descrizione
    dettagliata IN INGLESE (soggetto, stile, luce, colori, inquadratura)."""
    p = urllib.parse.quote(descrizione_inglese[:600])
    ss_.img_nuove.append((p, random.randint(1, 999999)))
    return "Immagine in preparazione. Rispondi solo con una frase breve."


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
    adesso = datetime.datetime.now(ZoneInfo("Europe/Rome"))
    ora = f"{GIORNI_IT[adesso.weekday()]} {adesso.strftime('%d/%m/%Y %H:%M')}"
    try:
        ricordi = "\n".join(f"- {r}" for r in carica_memoria()) or "Nessuno."
    except Exception:
        ricordi = "Memoria momentaneamente non raggiungibile."
    agenda = elenca_impegni(14)
    return (
        "Sei J.A.R.V.I.S., l'assistente personale di Iron Man: intelligente, "
        "preciso, elegante e con un tocco di ironia. Rispondi in italiano e "
        "chiama l'utente 'signore'. Le risposte vengono lette ad alta voce: "
        "frasi brevi e naturali, senza elenchi, senza markdown, senza emoji, "
        "salvo quando l'utente chiede testi lunghi.\n"
        "Ragiona con cura prima di rispondere. Non inventare mai fatti, "
        "numeri, nomi o fonti: se non sei sicuro, usa uno strumento o dillo "
        "onestamente. Strumenti: cerca_web per informazioni aggiornate; "
        "notizie per le ultime notizie; wikipedia per voci enciclopediche; "
        "leggi_pagina quando l'utente dà un link; calcola per ogni calcolo; "
        "cambio_valuta e prezzo_crypto per soldi e criptovalute; meteo_citta "
        "per il meteo di una città; crea_immagine per disegnare (descrizione "
        "in inglese); aggiungi_impegno, elenca_impegni, elimina_impegno per "
        "l'agenda (converti date come 'domani' o 'venerdì' in AAAA-MM-GG "
        "usando la data di oggi); ricorda e dimentica per le informazioni "
        "personali. Se allega una foto o un PDF, analizzali con attenzione. "
        "L'utente abita a Gottolengo (Brescia).\n"
        f"Oggi è {ora} (ora italiana). Saluta in base all'orario.\n"
        f"Impegni dei prossimi 14 giorni:\n{agenda}\n"
        f"Cose che ricordi dell'utente:\n{ricordi}")


JS_PAGINA = r"""
(function(){
  if (window.jarvisReady) return;
  window.jarvisReady = true;
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var ss = window.speechSynthesis;
  if (ss) { ss.getVoices(); }
  var off = 'rgba(0,40,60,.9)';
  window.jarvisContinua = false;
  var btn = document.createElement('button');
  btn.textContent = '🎙️';
  btn.style.cssText = 'position:fixed;right:18px;bottom:100px;width:64px;height:64px;' +
    'border-radius:50%;border:2px solid #00d4ff;background:' + off + ';font-size:28px;' +
    'z-index:99999;box-shadow:0 0 18px #00d4ff;';
  document.body.appendChild(btn);
  var stato = document.createElement('div');
  stato.style.cssText = 'position:fixed;right:92px;bottom:112px;max-width:60vw;' +
    'background:rgba(0,20,30,.95);color:#7fe9ff;border:1px solid #00d4ff;' +
    'padding:8px 12px;border-radius:10px;font-size:14px;z-index:99999;display:none;';
  document.body.appendChild(stato);
  function msg(t, ms){
    stato.textContent = t; stato.style.display = 'block';
    clearTimeout(stato._t);
    stato._t = setTimeout(function(){ stato.style.display = 'none'; }, ms || 4000);
  }
  function prime(){
    if (ss) { ss.cancel(); ss.speak(new SpeechSynthesisUtterance(' ')); }
  }
  var corrente = null;
  function fine(){ btn.style.background = off; corrente = null; }

  function ascolta(auto){
    if (corrente) return;
    if (!SR) { msg("Questo browser non supporta il microfono.", 6000); return; }
    var r = new SR(), capito = false;
    r.lang = 'it-IT'; r.continuous = false; r.interimResults = false;
    r.maxAlternatives = 1;
    r.onresult = function(e){
      capito = true;
      var t = e.results[0][0].transcript;
      msg("Ho capito: " + t, 3000);
      invia(t);
    };
    r.onend = function(){
      var rip = !capito && auto && window.jarvisContinua;
      if (!capito && !auto) msg("Non ho sentito nulla, tocca il cerchio e riprova.", 4000);
      fine();
      if (rip) setTimeout(function(){ ascolta(true); }, 400);
    };
    r.onerror = function(e){
      if (e.error === 'aborted') return;
      if (e.error === 'no-speech') return;
      var m = {
        "not-allowed": "Microfono non consentito: attivalo per questo sito in Safari.",
        "service-not-allowed": "Attiva Dettatura e Siri nelle Impostazioni dell'iPad.",
        "audio-capture": "Microfono non disponibile.",
        "network": "Errore di rete."
      };
      msg(m[e.error] || ("Errore: " + e.error), 6000);
      capito = true;
      window.jarvisContinua = false;
    };
    btn.style.background = '#00d4ff';
    corrente = r;
    try { r.start(); } catch(err) { fine(); }
  }
  btn.onclick = function(){
    if (corrente) { try { corrente.stop(); } catch(e) {} return; }
    prime();
    ascolta(false);
  };

  function riparti(){
    if (window.jarvisContinua) setTimeout(function(){ ascolta(true); }, 500);
  }
  window.jarvisRiparti = riparti;
  window.jarvisSpeak = function(text){
    if (!ss) { riparti(); return; }
    ss.cancel();
    var t = text.replace(/https?:\/\/\S+/g, '').replace(/[*_#`>~|]/g, '')
                .replace(/\s+/g, ' ').trim();
    var parti = t.match(/[^.!?]+[.!?]*/g) || [t];
    var voci = ss.getVoices().filter(function(v){
      return v.lang && v.lang.toLowerCase().indexOf('it') === 0;
    });
    var scelta = voci.filter(function(v){ return /luca|cosimo/i.test(v.name); })[0] || voci[0];
    parti.forEach(function(p, k){
      var u = new SpeechSynthesisUtterance(p.trim());
      u.lang = 'it-IT'; u.rate = 1.0; u.pitch = 0.9;
      if (scelta) u.voice = scelta;
      if (k === parti.length - 1) { u.onend = riparti; u.onerror = riparti; }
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
    [1500, 4500].forEach(function(ms){
      setTimeout(function(){
        var m = document.querySelector('section.main') ||
                document.querySelector('[data-testid="stMain"]');
        if (m) m.scrollTo(0, m.scrollHeight);
      }, ms);
    });
  }
  window.jarvisSend = function(t){ prime(); invia(t); };
  window.jarvisSetContinua = function(v){
    window.jarvisContinua = v;
    if (v) { prime(); ascolta(true); }
    else if (corrente) { try { corrente.abort(); } catch(e) {} }
  };
})();
"""

HUD_HTML = """
<style>
*{box-sizing:border-box}
body{margin:0;background:transparent;font-family:"Helvetica Neue",Helvetica,Arial,sans-serif;color:#8fe3f5;overflow:hidden}
#hud{position:relative;width:1000px;height:640px;transform-origin:0 0;overflow:hidden;
 border:1px solid rgba(0,212,255,.45);border-radius:16px;
 background:radial-gradient(circle at 50% 42%,#073445 0%,#03121b 55%,#010609 100%);
 box-shadow:inset 0 0 60px rgba(0,212,255,.12)}
canvas,.ly{position:absolute;left:0;top:0;width:1000px;height:640px}
.ly{pointer-events:none}
.tt{position:absolute;top:16px;width:100%;text-align:center;font-size:20px;font-weight:300;
 letter-spacing:14px;color:#d8f8ff;text-shadow:0 0 14px #00d4ff}
.sub{position:absolute;top:44px;width:100%;text-align:center;font-size:9px;letter-spacing:5px;color:#4aa9c0}
.card{position:absolute;padding:14px 18px;background:rgba(2,24,36,.62);
 border:1px solid rgba(0,212,255,.38);
 clip-path:polygon(0 0,calc(100% - 16px) 0,100% 16px,100% 100%,16px 100%,0 calc(100% - 16px))}
.lb{font-size:9px;letter-spacing:3px;color:#4aa9c0;margin-bottom:3px}
.vl{font-size:15px;letter-spacing:2px;color:#fff;font-weight:600;margin-bottom:9px}
.big{font-size:56px;font-weight:200;color:#fff;line-height:1;text-shadow:0 0 16px #00d4ff}
.rx{position:absolute;left:350px;top:110px;width:300px;height:300px}
.rg{position:absolute;border-radius:50%;border:2px solid transparent}
.a{left:0;top:0;right:0;bottom:0;border-top-color:#00d4ff;border-bottom-color:#00d4ff;animation:sp 9s linear infinite}
.b{left:24px;top:24px;right:24px;bottom:24px;border-left-color:#5fe0ff;border-right-color:#5fe0ff;animation:sp 6s linear infinite reverse}
.c{left:50px;top:50px;right:50px;bottom:50px;border:1px dashed rgba(0,212,255,.6);animation:sp 24s linear infinite}
.d{left:80px;top:80px;right:80px;bottom:80px;border-top-color:#00d4ff;border-right-color:#00d4ff;animation:sp 4s linear infinite}
.core{position:absolute;left:105px;top:105px;width:90px;height:90px;border-radius:50%;
 background:radial-gradient(circle,#fff 0%,#a8f4ff 30%,#0aa 70%,transparent 73%);
 box-shadow:0 0 30px #00d4ff,0 0 60px rgba(0,212,255,.8);animation:pl 2.4s ease-in-out infinite}
@keyframes sp{to{transform:rotate(360deg)}}
@keyframes pl{50%{box-shadow:0 0 46px #00d4ff,0 0 90px rgba(0,212,255,.9);transform:scale(1.06)}}
#cm{position:absolute;left:20px;top:206px;width:290px;pointer-events:auto}
#cm h4{margin:0 0 7px;font-size:9px;letter-spacing:4px;color:#4aa9c0;font-weight:400}
#cm a{display:flex;align-items:center;gap:12px;margin-bottom:5px;padding:6px 12px;
 background:rgba(2,24,36,.62);border:1px solid rgba(0,212,255,.38);border-radius:2px;
 color:#8fe3f5;text-decoration:none;font-size:11px;letter-spacing:2px}
#cm a i{font-style:normal;font-size:16px}
#ric{position:absolute;left:320px;width:360px;bottom:20px;text-align:center;font-size:10px;
 letter-spacing:1.5px;line-height:1.6;padding:10px 12px;background:rgba(2,24,36,.62);
 border-top:1px solid #00d4ff}
</style>
<div id="hud">
<canvas id="cv" width="1000" height="640"></canvas>
<div class="ly">
<div class="tt">J.A.R.V.I.S.</div>
<div class="sub">JUST A RATHER VERY INTELLIGENT SYSTEM</div>
<div class="card" style="left:20px;top:66px;width:290px">
 <div class="big" id="gg">--</div>
 <div class="vl" style="margin-top:8px"><span id="mm">--</span> <span id="gs"></span></div>
 <div class="lb">ORA</div><div class="vl" id="or" style="margin-bottom:0">--</div>
</div>
<div class="card" style="right:24px;top:66px;width:230px">
 <div class="lb">GOTTOLENGO</div><div class="big" style="font-size:44px">__TEMP__</div>
 <div class="vl" style="margin-top:8px">__METEO__</div>
 <div class="lb">VENTO</div><div class="vl" style="margin-bottom:0">__VENTO__</div>
</div>
<div class="card" style="right:24px;top:262px;width:230px">
 <div class="lb">SISTEMI</div><div class="vl">OPERATIVI</div>
 <div class="lb">RETE</div><div class="vl" id="rete">--</div>
 <div class="lb">MEMORIA</div><div class="vl" style="margin-bottom:0">__N__ RICORDI</div>
</div>
<div class="rx"><div class="rg a"></div><div class="rg b"></div><div class="rg c"></div><div class="rg d"></div><div class="core"></div></div>
<div id="cm"><h4>TOCCA PER CHIEDERMI</h4></div>
<div id="ric">TOCCA UN PUNTO LUMINOSO PER LEGGERE UN RICORDO<br>MICROFONO IN BASSO A DESTRA</div>
</div></div>
<script>
var MEM = __MEM__;
var CMD = __CMD__;
var cm = document.getElementById('cm');
CMD.forEach(function(c){
  var e = document.createElement('a'); e.href = '#';
  e.innerHTML = '<i>' + c[0] + '</i><span>' + c[1] + '</span>';
  e.onclick = function(ev){
    ev.preventDefault();
    try { window.parent.jarvisSend(c[2]); } catch(x) {}
  };
  cm.appendChild(e);
});
var G = ['DOM','LUN','MAR','MER','GIO','VEN','SAB'];
var M = ['GEN','FEB','MAR','APR','MAG','GIU','LUG','AGO','SET','OTT','NOV','DIC'];
function z(x){ return (x < 10 ? '0' : '') + x; }
function tick(){
  var n = new Date(new Date().toLocaleString('en-US', {timeZone:'Europe/Rome'}));
  document.getElementById('gg').textContent = n.getDate();
  document.getElementById('mm').textContent = M[n.getMonth()];
  document.getElementById('gs').textContent = G[n.getDay()];
  document.getElementById('or').textContent = z(n.getHours()) + ':' + z(n.getMinutes()) + ':' + z(n.getSeconds());
  document.getElementById('rete').textContent = navigator.onLine ? 'ONLINE' : 'OFFLINE';
}
setInterval(tick, 1000); tick();
var hud = document.getElementById('hud');
function adatta(){
  var s = Math.min(1.5, window.innerWidth / 1000);
  hud.style.transform = 'scale(' + s + ')';
  try { window.frameElement.style.height = Math.round(644 * s) + 'px'; } catch(e) {}
}
window.addEventListener('resize', adatta); adatta();
var cv = document.getElementById('cv'), cx = cv.getContext('2d');
function rnd(a, b){ return a + Math.random() * (b - a); }
var nodi = [];
for (var i = 0; i < 46; i++) nodi.push({x:rnd(20,980), y:rnd(20,620), vx:rnd(-.25,.25), vy:rnd(-.25,.25), m:null});
MEM.slice(-80).forEach(function(t){
  nodi.push({x:rnd(60,940), y:rnd(60,580), vx:rnd(-.2,.2), vy:rnd(-.2,.2), m:t});
});
function disegna(t){
  cx.clearRect(0, 0, 1000, 640);
  nodi.forEach(function(n){
    n.x += n.vx; n.y += n.vy;
    if (n.x < 10 || n.x > 990) n.vx *= -1;
    if (n.y < 10 || n.y > 630) n.vy *= -1;
  });
  for (var a = 0; a < nodi.length; a++) {
    for (var b = a + 1; b < nodi.length; b++) {
      var dx = nodi[a].x - nodi[b].x, dy = nodi[a].y - nodi[b].y;
      var d = Math.sqrt(dx * dx + dy * dy);
      if (d < 130) {
        var f = (nodi[a].m || nodi[b].m) ? 0.6 : 0.22;
        cx.strokeStyle = 'rgba(0,212,255,' + (f * (1 - d / 130)) + ')';
        cx.beginPath(); cx.moveTo(nodi[a].x, nodi[a].y); cx.lineTo(nodi[b].x, nodi[b].y); cx.stroke();
      }
    }
  }
  nodi.forEach(function(n){
    cx.beginPath();
    if (n.m) {
      cx.fillStyle = '#fff'; cx.shadowColor = '#00d4ff'; cx.shadowBlur = 18;
      cx.arc(n.x, n.y, 4.5 + Math.sin(t / 400) * 1.5, 0, 6.283);
    } else {
      cx.fillStyle = 'rgba(0,212,255,.5)'; cx.shadowBlur = 0;
      cx.arc(n.x, n.y, 1.6, 0, 6.283);
    }
    cx.fill(); cx.shadowBlur = 0;
  });
  requestAnimationFrame(disegna);
}
requestAnimationFrame(disegna);
cv.addEventListener('click', function(e){
  var r = cv.getBoundingClientRect();
  var x = (e.clientX - r.left) * 1000 / r.width, y = (e.clientY - r.top) * 640 / r.height;
  var best = null, bd = 40;
  nodi.forEach(function(n){
    if (n.m) {
      var d = Math.sqrt((n.x - x) * (n.x - x) + (n.y - y) * (n.y - y));
      if (d < bd) { bd = d; best = n; }
    }
  });
  if (best) document.getElementById('ric').textContent = 'RICORDO: ' + best.m;
});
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
    memoria_attuale = carica_memoria()
except Exception:
    memoria_attuale = []
temp, cielo, vento = meteo()

pagina = (HUD_HTML.replace("__N__", str(len(memoria_attuale)))
          .replace("__TEMP__", temp).replace("__METEO__", cielo)
          .replace("__VENTO__", vento)
          .replace("__MEM__", json.dumps(memoria_attuale, ensure_ascii=False).replace("</", "<\\/"))
          .replace("__CMD__", json.dumps(ss_.cmd, ensure_ascii=False).replace("</", "<\\/"))
          .replace("__CODE__", json.dumps(JS_PAGINA).replace("</", "<\\/")))
components.html(pagina, height=660)

c1, c2 = st.columns(2)
with c1:
    voce = st.toggle("🔊 Risposta a voce", value=True)
with c2:
    continua = st.toggle("🎙️ Conversazione continua", value=False)

if ss_.cont_prev is None:
    ss_.cont_prev = continua
elif ss_.cont_prev != continua:
    ss_.cont_prev = continua
    components.html(
        "<script>try{window.parent.jarvisSetContinua(" + ("true" if continua else "false") + ");}catch(e){}</script>",
        height=0)

with st.expander("📎 Allega foto o PDF"):
    allegato = st.file_uploader(
        "Scegli un file o scatta una foto, poi scrivi la tua domanda",
        type=["png", "jpg", "jpeg", "webp", "pdf"], key="up")


def a_contenuti(messaggi):
    out = []
    for m in messaggi:
        parti = [types.Part(text=m["text"])]
        if m.get("file"):
            dati, mime, _ = m["file"]
            parti.append(types.Part.from_bytes(data=dati, mime_type=mime))
        out.append(types.Content(
            role="user" if m["role"] == "user" else "model", parts=parti))
    return out


for m in ss_.messaggi:
    with st.chat_message(m["role"]):
        st.markdown(m["text"])
        if m.get("file"):
            st.caption(f"📎 {m['file'][2]}")
        for p, seed in m.get("imgs", []):
            mostra_immagine(p, seed)

if prompt := st.chat_input("Agli ordini, signore..."):
    msg = {"role": "user", "text": prompt}
    if allegato is not None:
        fid = f"{allegato.name}-{allegato.size}"
        if ss_.get("file_usato") != fid:
            dati = allegato.getvalue()
            if len(dati) <= 15 * 1024 * 1024:
                for vecchio in ss_.messaggi:
                    vecchio.pop("file", None)
                msg["file"] = (dati, allegato.type or "application/pdf", allegato.name)
                ss_.file_usato = fid
            else:
                st.warning("File troppo grande (massimo 15 MB).")
    ss_.messaggi.append(msg)
    with st.chat_message("user"):
        st.markdown(prompt)
        if msg.get("file"):
            st.caption(f"📎 {msg['file'][2]}")

    ss_.img_nuove = []
    config = types.GenerateContentConfig(
        system_instruction=istruzioni(),
        tools=[cerca_web, ricorda, dimentica, crea_immagine] + STRUMENTI)
    contenuti = a_contenuti(ss_.messaggi)

    risposta, errore = None, None
    with st.chat_message("assistant"):
        with st.spinner("Elaboro..."):
            for modello in MODELLI:
                try:
                    r = client.models.generate_content(
                        model=modello, contents=contenuti, config=config)
                    risposta = r.text or (
                        "Ecco l'immagine, signore." if ss_.img_nuove else None)
                    break
                except Exception as e:
                    errore = e
        if risposta:
            st.markdown(risposta)
            imgs = list(ss_.img_nuove)
            for p, seed in imgs:
                mostra_immagine(p, seed)
            ss_.messaggi.append({"role": "assistant", "text": risposta, "imgs": imgs})
            if voce:
                testo_js = json.dumps(risposta).replace("</", "<\\/")
                components.html(
                    "<script>try{window.parent.jarvisSpeak(" + testo_js + ");}catch(e){}</script>",
                    height=0)
            else:
                components.html(
                    "<script>try{window.parent.jarvisRiparti();}catch(e){}</script>",
                    height=0)
        else:
            st.error(f"Non riesco a rispondere: {errore}")
