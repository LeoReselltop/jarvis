"""Strumenti extra di Jarvis: ogni funzione e' uno strumento che l'AI puo' usare."""
import ast
import base64
import datetime
import ipaddress
import json
import operator
import re
import socket
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

import requests
import streamlit as st

TZ = ZoneInfo("Europe/Rome")
UA = {"User-Agent": "Mozilla/5.0 (Jarvis assistente personale)"}


# ---------- Archivio su GitHub (stesso della memoria) ----------
def _gh():
    return st.secrets.get("GITHUB_TOKEN"), st.secrets.get("GITHUB_REPO")


def _leggi(nome):
    token, repo = _gh()
    if not (token and repo):
        raise RuntimeError("archivio GitHub non configurato")
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    r = requests.get(f"https://api.github.com/repos/{repo}/contents/{nome}",
                     headers=h, timeout=10)
    if r.status_code == 404:
        return [], None
    r.raise_for_status()
    j = r.json()
    return json.loads(base64.b64decode(j["content"]).decode("utf-8")), j["sha"]


def _scrivi(nome, dati, sha):
    token, repo = _gh()
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    corpo = {"message": "agenda",
             "content": base64.b64encode(
                 json.dumps(dati, ensure_ascii=False).encode("utf-8")).decode()}
    if sha:
        corpo["sha"] = sha
    requests.put(f"https://api.github.com/repos/{repo}/contents/{nome}",
                 headers=h, json=corpo, timeout=10).raise_for_status()


# ---------- Agenda ----------
def aggiungi_impegno(data: str, ora: str, descrizione: str) -> str:
    """Aggiunge un impegno all'agenda. data nel formato AAAA-MM-GG, ora nel
    formato HH:MM (stringa vuota se non c'e' un orario), descrizione breve."""
    try:
        datetime.date.fromisoformat(data)
        voci, sha = _leggi("agenda.json")
        voci.append({"data": data, "ora": ora, "cosa": descrizione})
        voci.sort(key=lambda v: (v["data"], v["ora"]))
        _scrivi("agenda.json", voci, sha)
        return "Impegno salvato nell'agenda."
    except Exception as e:
        return f"Non sono riuscito a salvare l'impegno: {e}"


def elenca_impegni(giorni: int = 30) -> str:
    """Elenca gli impegni in agenda da oggi ai prossimi giorni."""
    try:
        voci, _ = _leggi("agenda.json")
        oggi = datetime.datetime.now(TZ).date()
        fine = oggi + datetime.timedelta(days=int(giorni))
        righe = [f"{v['data']} {v['ora']} {v['cosa']}".replace("  ", " ")
                 for v in voci if oggi.isoformat() <= v["data"] <= fine.isoformat()]
        return "\n".join(righe) or "Nessun impegno in questo periodo."
    except Exception as e:
        return f"Agenda non raggiungibile: {e}"


def elimina_impegno(parola_chiave: str) -> str:
    """Elimina dall'agenda gli impegni che contengono la parola chiave."""
    try:
        voci, sha = _leggi("agenda.json")
        nuove = [v for v in voci if parola_chiave.lower() not in v["cosa"].lower()]
        _scrivi("agenda.json", nuove, sha)
        return f"Eliminati {len(voci) - len(nuove)} impegni."
    except Exception as e:
        return f"Operazione non riuscita: {e}"


# ---------- Leggere una pagina web ----------
class _Testo(HTMLParser):
    def __init__(self):
        super().__init__()
        self.t, self.salta = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg", "head"):
            self.salta += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg", "head") and self.salta:
            self.salta -= 1

    def handle_data(self, d):
        if not self.salta and d.strip():
            self.t.append(d.strip())


def _url_sicuro(url):
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
    except Exception:
        return False
    return True


def leggi_pagina(url: str) -> str:
    """Legge il testo di una pagina web dal suo indirizzo (http o https),
    per riassumerla o rispondere a domande su di essa."""
    try:
        r = None
        for _ in range(4):
            if not _url_sicuro(url):
                return "Indirizzo non valido o non consentito."
            r = requests.get(url, headers=UA, timeout=12, allow_redirects=False)
            if r.is_redirect and r.headers.get("location"):
                url = urllib.parse.urljoin(url, r.headers["location"])
                continue
            break
        r.raise_for_status()
        if "html" not in r.headers.get("content-type", "") and "text" not in r.headers.get("content-type", ""):
            return "Questo tipo di file non si può leggere come pagina web."
        p = _Testo()
        p.feed(r.text)
        testo = " ".join(p.t)
        return testo[:12000] or "La pagina non contiene testo leggibile."
    except Exception as e:
        return f"Non riesco a leggere la pagina: {e}"


# ---------- Calcoli ----------
_OP = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
       ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}


def _val(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in _OP:
        a, b = _val(n.left), _val(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 100:
            raise ValueError("esponente troppo grande")
        return _OP[type(n.op)](a, b)
    if isinstance(n, ast.UnaryOp) and type(n.op) in _OP:
        return _OP[type(n.op)](_val(n.operand))
    raise ValueError("espressione non supportata")


def calcola(espressione: str) -> str:
    """Esegue un calcolo preciso. Usa solo numeri e + - * / ** % e parentesi.
    Per le percentuali scrivi per esempio 250*0.22."""
    try:
        e = espressione.replace(",", ".").replace("^", "**")
        return str(round(_val(ast.parse(e, mode="eval").body), 10))
    except Exception as ex:
        return f"Calcolo non riuscito: {ex}"


# ---------- Cambi e crypto ----------
def cambio_valuta(importo: float, da: str, a: str) -> str:
    """Converte una somma tra valute (codici EUR, USD, GBP, CHF, JPY...) con il cambio di oggi."""
    da, a = da.upper().strip(), a.upper().strip()
    for base in ("https://api.frankfurter.dev/v1", "https://api.frankfurter.app"):
        try:
            r = requests.get(f"{base}/latest", timeout=8,
                             params={"amount": importo, "from": da, "to": a})
            if r.ok:
                j = r.json()
                return f"{importo} {da} = {j['rates'][a]} {a} (cambio del {j['date']})"
        except Exception:
            continue
    return "Servizio dei cambi non disponibile o valuta non riconosciuta."


def prezzo_crypto(nome: str, valuta: str = "eur") -> str:
    """Prezzo attuale di una criptovaluta (nome inglese: bitcoin, ethereum, solana...)."""
    try:
        n, v = nome.lower().strip(), valuta.lower().strip()
        r = requests.get("https://api.coingecko.com/api/v3/simple/price", timeout=8,
                         params={"ids": n, "vs_currencies": v, "include_24hr_change": "true"})
        if r.status_code == 429:
            return "Troppe richieste al servizio dei prezzi, riprova tra un minuto."
        d = r.json().get(n)
        if not d:
            return "Criptovaluta non trovata. Usa il nome inglese, per esempio bitcoin."
        var = d.get(v + "_24h_change")
        extra = f" (variazione 24 ore: {round(var, 2)}%)" if var is not None else ""
        return f"{n}: {d[v]} {v.upper()}{extra}"
    except Exception as e:
        return f"Prezzo non disponibile: {e}"


# ---------- Wikipedia ----------
def wikipedia(argomento: str) -> str:
    """Cerca un argomento su Wikipedia in italiano e restituisce il riassunto."""
    try:
        s = requests.get("https://it.wikipedia.org/w/api.php", headers=UA, timeout=8,
                         params={"action": "opensearch", "search": argomento,
                                 "limit": 1, "format": "json"}).json()
        if not s[1]:
            return "Nessuna voce trovata su Wikipedia."
        titolo = s[1][0]
        r = requests.get("https://it.wikipedia.org/api/rest_v1/page/summary/"
                         + urllib.parse.quote(titolo.replace(" ", "_")),
                         headers=UA, timeout=8).json()
        link = r.get("content_urls", {}).get("desktop", {}).get("page", "")
        return f"{r.get('title')}: {r.get('extract', '')[:1500]}\nFonte: {link}"
    except Exception as e:
        return f"Wikipedia non raggiungibile: {e}"


# ---------- Meteo di qualsiasi città ----------
_METEO = {0: "sereno", 1: "quasi sereno", 2: "poco nuvoloso", 3: "coperto",
          45: "nebbia", 48: "nebbia", 51: "pioggerella", 53: "pioggerella",
          55: "pioggerella", 61: "pioggia", 63: "pioggia", 65: "pioggia forte",
          71: "neve", 73: "neve", 75: "neve forte", 80: "rovesci", 81: "rovesci",
          82: "rovesci forti", 95: "temporale", 96: "temporale", 99: "temporale"}


def meteo_citta(citta: str, giorni: int = 3) -> str:
    """Meteo attuale e previsioni (da 1 a 7 giorni) per una qualsiasi città."""
    try:
        g = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=8,
                         params={"name": citta, "count": 1, "language": "it"}).json()
        if not g.get("results"):
            return "Città non trovata."
        c = g["results"][0]
        n = max(1, min(int(giorni), 7))
        r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
            "latitude": c["latitude"], "longitude": c["longitude"],
            "current": "temperature_2m,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,"
                     "precipitation_probability_max,weather_code",
            "timezone": "auto", "forecast_days": n}).json()
        cur = r["current"]
        righe = [f"{c['name']}: ora {round(cur['temperature_2m'])} gradi, "
                 f"{_METEO.get(cur['weather_code'], 'variabile')}, "
                 f"vento {round(cur['wind_speed_10m'])} km/h."]
        d = r["daily"]
        for i, giorno in enumerate(d["time"]):
            righe.append(f"{giorno}: {round(d['temperature_2m_min'][i])}-"
                         f"{round(d['temperature_2m_max'][i])} gradi, "
                         f"{_METEO.get(d['weather_code'][i], 'variabile')}, "
                         f"pioggia {d['precipitation_probability_max'][i]}%")
        return "\n".join(righe)
    except Exception as e:
        return f"Meteo non disponibile: {e}"


# ---------- Notizie ----------
_FEED = {
    "italia": "https://www.ansa.it/sito/ansait_rss.xml",
    "mondo": "https://www.ansa.it/sito/notizie/mondo/mondo_rss.xml",
    "sport": "https://www.ansa.it/sito/notizie/sport/sport_rss.xml",
    "tecnologia": "https://www.ansa.it/sito/notizie/tecnologia/tecnologia_rss.xml",
    "economia": "https://www.ansa.it/sito/notizie/economia/economia_rss.xml",
    "cronaca": "https://www.ansa.it/sito/notizie/cronaca/cronaca_rss.xml",
}


def notizie(categoria: str = "italia", quante: int = 6) -> str:
    """Ultime notizie dai giornali (ANSA). Categorie: italia, mondo, sport,
    tecnologia, economia, cronaca."""
    try:
        url = _FEED.get(categoria.lower().strip(), _FEED["italia"])
        r = requests.get(url, headers=UA, timeout=10)
        r.raise_for_status()
        out, massimo = [], max(1, min(int(quante), 10))
        for it in ET.fromstring(r.content).iter("item"):
            t = (it.findtext("title") or "").strip()
            d = re.sub(r"<[^>]+>", "", it.findtext("description") or "").strip()
            out.append(f"- {t}. {d[:160]} ({(it.findtext('link') or '').strip()})")
            if len(out) >= massimo:
                break
        return "\n".join(out) or "Nessuna notizia trovata."
    except Exception as e:
        return f"Notizie non disponibili: {e}"


STRUMENTI = [leggi_pagina, calcola, cambio_valuta, prezzo_crypto, wikipedia,
             meteo_citta, notizie, aggiungi_impegno, elenca_impegni, elimina_impegno]
