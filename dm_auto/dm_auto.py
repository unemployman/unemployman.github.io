"""Commento con parola chiave → messaggio privato col link della mini-guida, per @unemploy_man.

Fatto in casa sulle API ufficiali di Meta (Instagram API with Instagram Login, host graph.instagram.com):
legge i commenti recenti degli ultimi reel, riconosce la parola chiave e manda una «private reply»
(una sola per commento, entro 7 giorni), poi risponde in pubblico al commento. Nessun webhook: gira a
intervalli con GitHub Actions (cron). Solo libreria standard, gira con il python3 dei runner.

Uso:
    python3 dm_auto.py giro --prova                 # stampa cosa farebbe, non manda niente
    python3 dm_auto.py giro                         # manda davvero
    python3 dm_auto.py rinnova                      # rinnova il token e aggiorna il Secret IG_TOKEN

Ambiente:
    IG_TOKEN      token long-lived dell'account Instagram (mai su file)
    DM_BASE_URL   indirizzo del sito delle guide, sostituisce {BASE} nei messaggi
    GH_TOKEN      (solo «rinnova») token GitHub con permesso di scrivere i Secret del repository
    GITHUB_REPOSITORY  (solo «rinnova») owner/nome, lo mette GitHub Actions da solo

Rapporto con le fonti: documenti/2026-12-28_ricerca_dm-automatici-in-casa.md
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol, Self

QUI = Path(__file__).resolve().parent
API = "https://graph.instagram.com/v27.0"
API_FB = "https://graph.facebook.com/v27.0"  # token «EAA…» della configurazione con accesso unificato (non scade)
FINESTRA = timedelta(days=7)  # private reply solo entro 7 giorni dal commento
LIMITE_BYTE = 1000  # testo del messaggio: UTF-8, al massimo 1000 byte
MAX_TENTATIVI = 3
CODICI_TOKEN = {190}  # token scaduto o revocato
CODICI_LIMITE = {4, 17, 32, 613}  # limiti di chiamate: si ferma il giro


class ErroreApi(Exception):
    """Errore restituito dalla Graph API, con codice Meta."""

    def __init__(self, stato: int, codice: int | None, messaggio: str) -> None:
        super().__init__(f"HTTP {stato}, codice {codice}: {messaggio}")
        self.stato = stato
        self.codice = codice


class ErroreConfig(Exception):
    """Configurazione o messaggi non validi."""


# ---------------------------------------------------------------- testo e parole chiave


def normalizza(testo: str, minuscole: bool = True) -> str:
    """Toglie accenti e segni diacritici; con minuscole=True confronta senza maiuscole."""
    s = unicodedata.normalize("NFKD", testo)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.casefold() if minuscole else s


def _parola(chiave: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![0-9a-z]){re.escape(chiave)}(?![0-9a-z])", re.IGNORECASE)


def trova_parola(
    testo: str,
    chiavi: list[str],
    ambigue: set[str],
    alias: dict[str, str] | None = None,
    richieste: set[str] | frozenset[str] = frozenset(),
) -> str | None:
    """Prima parola chiave presente nel commento, come parola intera.

    Le chiavi «ambigue» (per esempio AI, che in italiano è anche una preposizione, COSTA in «quanto costa»,
    2027 in «ci vado nel 2027») valgono solo se il commento è soltanto la parola, con emoji e punteggiatura,
    oppure se scritte in maiuscolo dentro un commento che non è tutto in maiuscolo («QUANTO COSTA?» non vale);
    le chiavi senza lettere valgono solo da sole. Sotto un reel la cui didascalia chiede quella parola
    («richieste») valgono come le altre. «alias» porta grafie diverse sulla chiave vera (TAILANDIA → THAILANDIA).
    """
    alias = alias or {}
    norm = normalizza(testo)
    nudo = re.sub(r"[^0-9a-z]+", "", norm)
    tutto_maiuscolo = not re.search(r"[a-z]", normalizza(testo, False))
    candidati = [(c, c) for c in chiavi] + [(a, v) for a, v in alias.items() if v in chiavi]
    trovate: list[tuple[int, str]] = []
    for parola, chiave in candidati:
        k = normalizza(parola)
        if chiave.upper() in ambigue and chiave.upper() not in richieste:
            if nudo == k:
                trovate.append((0, chiave))
                continue
            if tutto_maiuscolo or not re.search(r"[a-z]", k):
                continue
            m = re.search(
                rf"(?<![0-9A-Za-z]){re.escape(normalizza(parola, False).upper())}(?![0-9A-Za-z])",
                normalizza(testo, False),
            )
        else:
            m = _parola(k).search(norm)
        if m:
            trovate.append((m.start(), chiave))
    if trovate:
        return min(trovate)[1]
    return _quasi_parola(norm, candidati, ambigue, richieste)


def _senza_ripetute(s: str) -> str:
    """«baliii» → «bali», «caffeee» → «cafe»: le lettere ripetute di fila contano una volta."""
    return re.sub(r"(.)\1+", r"\1", s)


def _distanza(a: str, b: str) -> int:
    """Errori di battitura tra due parole: lettera in più, in meno, sbagliata o due lettere scambiate."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            costo = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + costo)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


def _quasi_parola(
    norm: str, candidati: list[tuple[str, str]], ambigue: set[str], richieste: set[str] | frozenset[str]
) -> str | None:
    """Seconda passata, tollerante: parole chiave scritte con un errore di battitura («thailandai», «pioggie»).

    Lettere ripetute sempre ridotte a una («looooop», «cafe» per CAFFE) dalle 4 lettere in su; un errore vero
    (lettera in più, in meno, sbagliata o scambiata) solo dalle 6 lettere, due dalle 9: su COSTA o LOOP un errore
    darebbe «costo» o «lupo». Le ambigue non chieste dalla didascalia valgono solo se il commento è quella sola
    parola.
    """
    parole = re.findall(r"[0-9a-z]+", norm)
    migliore: tuple[int, int, str] | None = None
    for pos, parola in enumerate(parole):
        p = _senza_ripetute(parola)
        for nome, chiave in candidati:
            k = normalizza(nome)
            if len(k) < 4 or not k.isalpha():
                continue
            if chiave.upper() in ambigue and chiave.upper() not in richieste and len(parole) != 1:
                continue
            massimo = 0 if len(k) < 6 else 1 if len(k) < 9 else 2
            errori = min(_distanza(p, _senza_ripetute(k)), _distanza(parola, k))
            if errori <= massimo and (migliore is None or (errori, pos) < migliore[:2]):
                migliore = (errori, pos, chiave)
    return migliore[2] if migliore else None


def leggi_messaggi(percorso: Path, base: str | None) -> dict[str, str]:
    """Legge messaggi.md (blocchi «**PAROLA** (titolo)» seguiti dal testo) o messaggi.json ({PAROLA: testo})."""
    grezzo = percorso.read_text(encoding="utf-8")
    if percorso.suffix == ".json":
        messaggi = {k.upper(): v.strip() for k, v in json.loads(grezzo).items() if not k.startswith("_")}
    else:
        messaggi = {}
        blocchi = re.split(r"^\*\*([^*\n]+)\*\*.*$", grezzo, flags=re.MULTILINE)
        for i in range(1, len(blocchi) - 1, 2):
            chiave = blocchi[i].strip().upper()
            testo = blocchi[i + 1].strip()
            if testo:
                messaggi[chiave] = testo
    if not messaggi:
        raise ErroreConfig(f"nessun messaggio trovato in {percorso}")
    for chiave, testo in list(messaggi.items()):
        if "{BASE}" in testo:
            if not base:
                raise ErroreConfig("i messaggi contengono {BASE}: impostare DM_BASE_URL")
            testo = testo.replace("{BASE}", base.rstrip("/"))
            messaggi[chiave] = testo
        if len(testo.encode("utf-8")) > LIMITE_BYTE:
            raise ErroreConfig(f"messaggio {chiave} oltre {LIMITE_BYTE} byte")
    return messaggi


# ---------------------------------------------------------------- stato (solo impronte, il repository è pubblico)


def impronta(*parti: str) -> str:
    return hashlib.sha256("|".join(parti).encode()).hexdigest()[:20]


@dataclass
class Stato:
    fatti: dict[str, str] = field(default_factory=dict)  # impronta commento → data
    persone: dict[str, str] = field(default_factory=dict)  # impronta (persona, reel, parola) → data
    falliti: dict[str, int] = field(default_factory=dict)  # impronta commento → tentativi
    ultimo_giro: str = ""

    @classmethod
    def carica(cls, percorso: Path) -> Self:
        if not percorso.exists():
            return cls()
        d = json.loads(percorso.read_text(encoding="utf-8"))
        return cls(d.get("fatti", {}), d.get("persone", {}), d.get("falliti", {}), d.get("ultimo_giro", ""))

    def salva(self, percorso: Path, oggi: datetime) -> None:
        limite = (oggi - timedelta(days=30)).date().isoformat()
        self.fatti = {k: v for k, v in self.fatti.items() if v >= limite}
        self.persone = {k: v for k, v in self.persone.items() if v >= limite}
        dati = {
            "_nota": "Impronte sha256 troncate: nessun dato leggibile.",
            "ultimo_giro": self.ultimo_giro,
            "fatti": dict(sorted(self.fatti.items())),
            "persone": dict(sorted(self.persone.items())),
            "falliti": dict(sorted(self.falliti.items())),
        }
        tmp = percorso.with_suffix(".tmp")
        tmp.write_text(json.dumps(dati, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, percorso)


# ---------------------------------------------------------------- API


class Client(Protocol):
    def get(self, percorso: str, parametri: dict[str, str]) -> dict[str, Any]: ...
    def post(self, percorso: str, corpo: dict[str, Any]) -> dict[str, Any]: ...


class ClientGraph:
    """Chiamate HTTP alla Graph API di Instagram col token nell'intestazione Authorization."""

    def __init__(self, token: str, base: str = API) -> None:
        self.token = token
        self.base = base

    def _chiama(self, req: urllib.request.Request) -> dict[str, Any]:
        req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode()).get("error", {})
            except json.JSONDecodeError:
                err = {}
            raise ErroreApi(e.code, err.get("code"), err.get("message", e.reason)) from None

    def get(self, percorso: str, parametri: dict[str, str]) -> dict[str, Any]:
        url = percorso if percorso.startswith("http") else f"{self.base}/{percorso}"
        if parametri:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(parametri)
        return self._chiama(urllib.request.Request(url))

    def post(self, percorso: str, corpo: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(f"{self.base}/{percorso}", data=json.dumps(corpo).encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        return self._chiama(req)


CAMPI_COMMENTO = "id,text,timestamp,username,user,from"


def commenti_recenti(api: Client, media_id: str, da: datetime) -> list[dict[str, Any]]:
    """Commenti e risposte di un reel creati dopo «da» (l'API li dà dal più nuovo, 50 per pagina)."""
    campi = f"{CAMPI_COMMENTO},replies{{{CAMPI_COMMENTO}}}"
    out: list[dict[str, Any]] = []
    pagina: dict[str, Any] = api.get(f"{media_id}/comments", {"fields": campi, "limit": "50"})
    for _ in range(10):
        vecchi = False
        for c in pagina.get("data", []):
            if quando(c) < da:
                vecchi = True
            else:
                out.append(c)
            for r in c.get("replies", {}).get("data", []):
                if quando(r) >= da:
                    out.append({**r, "parent_id": c["id"]})
        prossima = pagina.get("paging", {}).get("next")
        if vecchi or not prossima:
            break
        pagina = api.get(prossima, {})
    return out


def quando(c: dict[str, Any]) -> datetime:
    return datetime.strptime(c["timestamp"], "%Y-%m-%dT%H:%M:%S%z")


def e_mio(c: dict[str, Any], io_id: str, io_nome: str) -> bool:
    """Il campo «user» arriva solo per i commenti dell'account stesso."""
    return bool(c.get("user")) or c.get("from", {}).get("id") == io_id or c.get("username") == io_nome


# ---------------------------------------------------------------- giro


def testo_privato(messaggio: str, firma: str) -> str:
    """Messaggio con la firma in fondo, se resta nel limite di byte; altrimenti il messaggio da solo."""
    con = f"{messaggio}\n\n{firma}" if firma else messaggio
    return con if len(con.encode("utf-8")) <= LIMITE_BYTE else messaggio


@dataclass
class Config:
    n_reel: int = 20
    ig_id: str = ""  # serve coi token «EAA…»: lì «me» è l'utente di sistema, non l'account Instagram
    ambigue: set[str] = field(default_factory=lambda: {"AI", "COSTA", "2027"})
    alias: dict[str, str] = field(default_factory=dict)
    firma: str = ""  # riga in fondo a ogni messaggio privato (es. «🤖 Messaggio automatico»), se ci sta nel limite
    risposte_pubbliche: list[str] = field(default_factory=lambda: ["Ti ho scritto in privato 📩"])

    @classmethod
    def carica(cls, percorso: Path) -> Self:
        d = json.loads(percorso.read_text(encoding="utf-8")) if percorso.exists() else {}
        c = cls()
        c.n_reel = int(d.get("n_reel", c.n_reel))
        c.ig_id = str(d.get("ig_id", c.ig_id))
        c.ambigue = {a.upper() for a in d.get("ambigue", c.ambigue)}
        c.alias = {k.upper(): v.upper() for k, v in d.get("alias", c.alias).items()}
        c.firma = str(d.get("firma", c.firma))
        c.risposte_pubbliche = d.get("risposte_pubbliche", c.risposte_pubbliche) or c.risposte_pubbliche
        return c


def giro(
    api: Client,
    messaggi: dict[str, str],
    cfg: Config,
    stato: Stato,
    salva: Any,
    prova: bool,
    adesso: datetime | None = None,
    scrivi: Any = print,
) -> dict[str, int]:
    """Un passaggio completo. Ritorna i conteggi; solleva ErroreApi per token scaduto o limiti di chiamate."""
    adesso = adesso or datetime.now(UTC)
    da = adesso - FINESTRA
    conti = {"commenti": 0, "inviati": 0, "saltati": 0, "falliti": 0}
    io = api.get(cfg.ig_id, {"fields": "id,username"}) if cfg.ig_id else api.get("me", {"fields": "user_id,username"})
    io_id, io_nome = str(io.get("user_id", io.get("id", ""))), io.get("username", "")
    media = api.get(f"{io_id}/media", {"fields": "id,media_product_type,timestamp,permalink,caption", "limit": "50"})
    reel = [m for m in media.get("data", []) if m.get("media_product_type") == "REELS"][: cfg.n_reel]
    chiavi = list(messaggi)
    for m in reel:
        didascalia = normalizza(m.get("caption", "") or "")
        richieste = {k.upper() for k in chiavi if _parola(normalizza(k)).search(didascalia)}
        for c in commenti_recenti(api, m["id"], da):
            conti["commenti"] += 1
            if e_mio(c, io_id, io_nome):
                continue
            chiave = trova_parola(c.get("text", ""), chiavi, cfg.ambigue, cfg.alias, richieste)
            if not chiave:
                continue
            k = impronta("c", c["id"])
            persona = c.get("from", {}).get("id") or c.get("username") or c["id"]
            kp = impronta("p", persona, m["id"], chiave)
            gia_risposto = any(e_mio(r, io_id, io_nome) for r in c.get("replies", {}).get("data", []))
            if k in stato.fatti or kp in stato.persone or gia_risposto:
                conti["saltati"] += 1
                continue
            if stato.falliti.get(k, 0) >= MAX_TENTATIVI:
                conti["saltati"] += 1
                continue
            pubblica = cfg.risposte_pubbliche[int(k, 16) % len(cfg.risposte_pubbliche)]
            # Le risposte vanno sotto il commento principale: per una risposta in un filo si cita la persona.
            dove = c.get("parent_id") or c["id"]
            if c.get("parent_id") and c.get("username"):
                pubblica = f"@{c['username']} {pubblica}"
            riga = f"{m.get('permalink', m['id'])} · «{c.get('text', '')[:60]}» → {chiave}"
            if prova:
                scrivi(f"[prova] manderei {chiave} e risponderei «{pubblica}»: {riga}")
                conti["inviati"] += 1
                continue
            try:
                api.post(
                    f"{io_id}/messages",
                    {
                        "recipient": {"comment_id": c["id"]},
                        "message": {"text": testo_privato(messaggi[chiave], cfg.firma)},
                    },
                )
            except ErroreApi as e:
                if e.codice in CODICI_TOKEN or e.codice in CODICI_LIMITE:
                    raise
                stato.falliti[k] = stato.falliti.get(k, 0) + 1
                conti["falliti"] += 1
                scrivi(f"privato non mandato ({e}): {riga}")
                salva()
                continue
            oggi = adesso.date().isoformat()
            stato.fatti[k] = oggi
            stato.persone[kp] = oggi
            stato.falliti.pop(k, None)
            salva()
            conti["inviati"] += 1
            scrivi(f"mandato: {riga}")
            try:
                api.post(f"{dove}/replies", {"message": pubblica})
            except ErroreApi as e:
                if e.codice in CODICI_TOKEN or e.codice in CODICI_LIMITE:
                    raise
                scrivi(f"risposta pubblica non riuscita ({e}): {riga}")
    stato.ultimo_giro = adesso.date().isoformat()
    return conti


# ---------------------------------------------------------------- rinnovo del token


def rinnova(token: str, repo: str, api_get: Any = None, esegui: Any = subprocess.run) -> int:
    """Rinnova il token long-lived (deve avere almeno 24 ore) e lo scrive nel Secret IG_TOKEN, senza stamparlo."""
    api_get = api_get or (
        lambda: ClientGraph(token, "https://graph.instagram.com").get(
            "refresh_access_token", {"grant_type": "ig_refresh_token", "access_token": token}
        )
    )
    nuovo = api_get()
    valore = nuovo.get("access_token")
    if not valore:
        raise ErroreConfig("risposta senza access_token")
    esegui(
        ["gh", "secret", "set", "IG_TOKEN", "--repo", repo],
        input=valore.encode(),
        check=True,
        stdout=subprocess.DEVNULL,
    )
    giorni = int(nuovo.get("expires_in", 0)) // 86400
    print(f"token rinnovato, valido ancora {giorni} giorni")
    return giorni


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "dm_auto").splitlines()[0])
    sub = p.add_subparsers(dest="comando", required=True)
    g = sub.add_parser("giro", help="legge i commenti e manda i messaggi")
    g.add_argument("--prova", action="store_true", help="stampa cosa farebbe senza mandare niente")
    g.add_argument("--messaggi", type=Path, default=QUI.parent / "linkinbio" / "messaggi.md")
    g.add_argument("--config", type=Path, default=QUI / "config.json")
    g.add_argument("--stato", type=Path, default=QUI / "stato.json")
    sub.add_parser("rinnova", help="rinnova il token e aggiorna il Secret IG_TOKEN")
    a = p.parse_args(argv)

    token = os.environ.get("IG_TOKEN", "").strip()  # incollato dagli appunti può avere spazi o a capo
    if not token:
        print("manca IG_TOKEN nell'ambiente", file=sys.stderr)
        return 2
    try:
        if a.comando == "rinnova":
            repo = os.environ.get("GITHUB_REPOSITORY", "")
            if not repo:
                print("manca GITHUB_REPOSITORY", file=sys.stderr)
                return 2
            if token.startswith("EAA"):
                print("token dell'utente di sistema: non scade, niente da rinnovare")
                return 0
            rinnova(token, repo)
            return 0
        messaggi = leggi_messaggi(a.messaggi, os.environ.get("DM_BASE_URL"))
        cfg = Config.carica(a.config)
        stato = Stato.carica(a.stato)
        adesso = datetime.now(UTC)

        def salva() -> None:
            if not a.prova:
                stato.salva(a.stato, adesso)

        if token.startswith("EAA"):
            if not cfg.ig_id:
                raise ErroreConfig("token di tipo Facebook: serve «ig_id» in config.json")
            api = ClientGraph(token, API_FB)
        else:
            cfg.ig_id = ""
            api = ClientGraph(token)
        conti = giro(api, messaggi, cfg, stato, salva, a.prova, adesso)
        salva()
        print("giro: " + ", ".join(f"{k} {v}" for k, v in conti.items()))
        return 0
    except ErroreApi as e:
        if e.codice in CODICI_TOKEN:
            tipo = "Instagram" if token.startswith("IG") else "Facebook" if token.startswith("EAA") else "sconosciuto"
            print(
                f"TOKEN NON VALIDO ({len(token)} caratteri, tipo {tipo}): rigenerarlo (PASSI.md, passo 6). {e}",
                file=sys.stderr,
            )
        elif e.codice in CODICI_LIMITE:
            print(f"limite di chiamate raggiunto, riprovo al prossimo giro. {e}", file=sys.stderr)
            return 0
        else:
            print(f"errore API: {e}", file=sys.stderr)
        return 1
    except ErroreConfig as e:
        print(f"configurazione: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
