"""Link in bio e mini-guide di @unemploy_man: genera il sito statico e i testi dei messaggi privati.

Uso:
    python3 genera.py BASE [--uscita CARTELLA] [--fino-a N]

    BASE      indirizzo dove starà il sito, senza «/» finale (es. https://esempio.github.io/unemployman).
              Finisce nei link di messaggi.md e risposte_rapide.md; le pagine tra loro usano link relativi,
              quindi il sito si apre anche da file:// .
    --uscita  cartella del sito (predefinita: sito/ accanto a questo script). Viene riscritta.
    --fino-a  nella guida 2027 mostra le puntate fino alla N; le altre restano «in arrivo» (predefinito 10).

Dati: dati.json (guide, testi, messaggi) e ../mappa_pubblica/posti.csv (posti già verificati).
Scrive: <uscita>/index.html, una pagina per guida, logo.png; accanto allo script messaggi.md e risposte_rapide.md.
Si ferma con errore se un posto manca in posti.csv o se in un testo compare una cifra di soldi.
Nessuna dipendenza: solo libreria standard (il logo si rimpicciolisce con sips di macOS, altrimenti si copia).
"""

import argparse
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path

QUI = Path(__file__).resolve().parent
DATI = QUI / "dati.json"
POSTI = QUI.parent / "mappa_pubblica" / "posti.csv"
ELENCHI = QUI.parent / "mappa_pubblica"  # elenchi_*.csv: elenco,link,posti,saltati (elenchi Google Maps pubblici)
LOGO = (
    QUI / "logo.png" if (QUI / "logo.png").exists() else QUI.parents[2] / "documenti" / "account_logo-UnemployMan.png"
)
LIMITE_SCORCIATOIA = 15  # Instagram, Risposte salvate [D: guide di terzi, nessuna pagina ufficiale]
SOLDI = re.compile(r"[€$฿£¥]|\b(euro|dollar\w*|baht|aud|usd|thb|cny|yuan|rmb|prezz\w*|spes[ae]\w*)\b", re.IGNORECASE)


def esc(t: str) -> str:
    return html.escape(t, quote=True)


def leggi_elenchi() -> dict[str, str]:
    """Titolo dell'elenco Google Maps → link di condivisione, dagli elenchi_*.csv già verificati."""
    out: dict[str, str] = {}
    for f in sorted(ELENCHI.glob("elenchi_?.csv")):
        with f.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r.get("link", "").startswith("https://"):
                    out[r["elenco"].strip()] = r["link"].strip()
    return out


def nome_elenco(titolo: str) -> str:
    return titolo.split("·", 1)[-1].strip()


def maps_coord(lat: str, lon: str) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={lat}%2C{lon}"


def maps_nome(nome: str) -> str:
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(nome)


def leggi_posti() -> dict[str, dict]:
    with POSTI.open(encoding="utf-8", newline="") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def controlla_soldi(testo: str, dove: str, errori: list[str]) -> None:
    for m in SOLDI.finditer(testo):
        errori.append(f"{dove}: parola di soldi «{m.group(0)}» in «{testo[:80]}»")


def link_reel(p: dict) -> str:
    if p.get("tiktok"):
        return f"https://www.tiktok.com/@unemploy_man/video/{p['tiktok']}"
    if p.get("instagram"):
        return f"https://www.instagram.com/reel/{p['instagram']}/"
    return ""


def voce_da_posto(v: dict, posti: dict, errori: list[str], dove: str) -> dict:
    """Unisce una voce di dati.json col suo posto in posti.csv; i campi della voce vincono."""
    pid = v.get("posto")
    p = posti.get(pid) if pid else None
    if pid and p is None:
        errori.append(f"{dove}: posto «{pid}» assente in posti.csv")
        p = {}
    p = p or {}
    titolo = v.get("titolo") or p.get("nome", "")
    out = {
        "titolo": titolo,
        "testo": v.get("testo") or v.get("cosa") or p.get("cosa", ""),
        "trucco": v.get("trucco", p.get("trucco", "") if "testo" not in v else ""),
        "extra": v.get("extra", ""),
        "arrivo": v.get("arrivo", ""),
        "quando": v.get("quando") or (p.get("quando", "") if "testo" not in v else ""),
        "reel": link_reel(p) if "testo" not in v else "",
        "puntata": v.get("puntata"),
    }
    if v.get("maps"):
        out["maps"] = maps_nome(v["maps"])
    elif p.get("lat") and p.get("lon"):
        out["maps"] = maps_coord(p["lat"], p["lon"])
    else:
        out["maps"] = ""
    if not out["titolo"] or not out["testo"]:
        errori.append(f"{dove}: voce senza titolo o testo")
    for campo in ("titolo", "testo", "trucco", "extra", "arrivo", "quando"):
        if out[campo]:
            controlla_soldi(out[campo], f"{dove} › {campo}", errori)
    return out


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fbf8f2,#0a1b22);--card:light-dark(#ffffff,#10262f);
--ink:light-dark(#13262e,#eaf2f1);--soft:light-dark(#4b5f66,#a9bcbf);--mare:#0f5e78;--coral:#e8492a;
--giallo:#ffd64d;--riga:light-dark(#e6dfd1,#1f3740);--link:light-dark(#0c5a74,#7fd3ec)}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:var(--link)}
.wrap{max-width:560px;margin:0 auto;padding:0 18px}
header{background:var(--mare);color:#fff;padding:28px 0 26px}
header .su{display:inline-block;color:#fff;text-decoration:none;font-size:15px;opacity:.85;margin-bottom:14px}
header h1{font-size:28px;line-height:1.15;margin:0;letter-spacing:-.01em}
header p{margin:10px 0 0;font-size:18px;color:#e3f1f4}
.chiave{display:inline-block;margin-top:16px;background:var(--giallo);color:#13262e;border-radius:999px;
padding:7px 14px;font-weight:700;font-size:15px}
main{padding:22px 0 8px}
ol.voci,ul.voci{list-style:none;margin:0;padding:0;counter-reset:n}
.voci>li{background:var(--card);border:1px solid var(--riga);border-radius:16px;padding:16px 16px 14px;
margin:0 0 14px;position:relative}
ol.voci>li{padding-left:60px;counter-increment:n}
ol.voci>li::before{content:counter(n);position:absolute;left:14px;top:15px;width:34px;height:34px;
border-radius:50%;background:var(--coral);color:#fff;font-weight:800;display:grid;place-items:center;font-size:17px}
ol.voci>li[data-n]::before{content:attr(data-n)}
.voci h2,.voci h3{font-size:19px;line-height:1.25;margin:2px 0 6px}
.voci p{margin:6px 0 0}
.quando{color:var(--soft);font-size:15.5px}
.quando b{color:var(--ink)}
.azioni{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.azioni a{display:inline-flex;align-items:center;min-height:40px;padding:8px 14px;border-radius:999px;
border:1px solid var(--riga);text-decoration:none;font-weight:600;font-size:15px}
li.presto{opacity:.6;border-style:dashed}
h2.sez{font-size:15px;text-transform:uppercase;letter-spacing:.08em;color:var(--soft);margin:26px 0 10px}
.altre{display:grid;gap:10px;margin:0;padding:0;list-style:none}
.altre a,.bottone{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:56px;
padding:14px 18px;border-radius:16px;background:var(--card);border:1px solid var(--riga);color:var(--ink);
text-decoration:none;font-weight:650}
.altre a span,.bottone span{flex:none;background:var(--giallo);color:#13262e;border-radius:999px;padding:3px 10px;
font-size:13px;font-weight:800}
.bottone.mappa{margin-top:14px;min-height:50px;font-size:16px}
.profili{display:flex;gap:10px;margin:6px 0 0}
.profili a{flex:1;text-align:center;min-height:50px;display:grid;place-items:center;border-radius:14px;
background:var(--mare);color:#fff;text-decoration:none;font-weight:700}
footer{color:var(--soft);font-size:14px;padding:22px 0 36px}
.home header{text-align:center;padding:36px 0 30px}
.home header img{width:112px;height:112px;border-radius:50%;background:#fff;border:3px solid var(--giallo)}
.home header h1{margin-top:12px}
.parole{display:flex;flex-wrap:wrap;gap:8px;margin:0;padding:0;list-style:none}
.parole li{background:var(--card);border:1px solid var(--riga);border-radius:12px;padding:8px 12px;font-size:15px}
.parole b{background:var(--giallo);color:#13262e;border-radius:6px;padding:1px 6px}
:focus-visible{outline:3px solid var(--giallo);outline-offset:2px}
"""


def pagina(titolo: str, descrizione: str, corpo: str, home: bool = False) -> str:
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{esc(titolo)}</title>
<meta name="description" content="{esc(descrizione)}">
<meta property="og:title" content="{esc(titolo)}">
<meta property="og:description" content="{esc(descrizione)}">
<link rel="icon" href="logo.png">
<style>{CSS}</style>
</head>
<body{' class="home"' if home else ""}>
{corpo}
</body>
</html>
"""


def html_voce(v: dict, presto: bool = False) -> str:
    n = f' data-n="{v["puntata"]}"' if v.get("puntata") else ""
    if presto:
        return f'<li class="presto"{n}><h2>In arrivo</h2><p>La puntata {v["puntata"]} esce a breve.</p></li>'
    righe = [f"<h2>{esc(v['titolo'])}</h2>", f"<p>{esc(v['testo'])}</p>"]
    if v["trucco"]:
        righe.append(f"<p><b>Trucco:</b> {esc(v['trucco'])}</p>")
    if v["extra"]:
        righe.append(f"<p>{esc(v['extra'])}</p>")
    if v["arrivo"]:
        righe.append(f"<p><b>Come arrivarci:</b> {esc(v['arrivo'])}</p>")
    if v["quando"]:
        righe.append(f'<p class="quando"><b>Quando:</b> {esc(v["quando"])}</p>')
    azioni = []
    if v["maps"]:
        azioni.append(f'<a href="{esc(v["maps"])}" rel="noopener">📍 Google Maps</a>')
    if v["reel"]:
        azioni.append(f'<a href="{esc(v["reel"])}" rel="noopener">▶ Guarda il reel</a>')
    if azioni:
        righe.append(f'<div class="azioni">{"".join(azioni)}</div>')
    return f"<li{n}>{''.join(righe)}</li>"


def html_altre(guide: list[dict], tranne: str | None) -> str:
    voci = "".join(
        f'<li><a href="{g["file"]}.html">{esc(g["bottone"])}<span>{esc(g["chiave"])}</span></a></li>'
        for g in guide
        if g["file"] != tranne
    )
    return f'<ul class="altre">{voci}</ul>'


def html_profili(prof: dict) -> str:
    return (
        f'<div class="profili"><a href="{esc(prof["instagram"])}" rel="noopener">Instagram</a>'
        f'<a href="{esc(prof["tiktok"])}" rel="noopener">TikTok</a></div>'
    )


def html_mappa(link: str | None) -> str:
    if not link:
        return ""
    return (
        f'<a class="bottone mappa" href="{esc(link)}" rel="noopener">📍 Salva tutti i posti in Google Maps'
        f"<span>Segui</span></a>"
    )


def html_mappe(elenchi: dict[str, str]) -> str:
    if not elenchi:
        return ""
    voci = "".join(
        f'<li><a href="{esc(l)}" rel="noopener">📍 {esc(nome_elenco(t))}<span>Segui</span></a></li>'
        for t, l in elenchi.items()
    )
    return (
        '<h2 class="sez">Mappe da salvare</h2>'
        "<p>Apri la mappa e tocca «Segui»: i posti restano nelle tue mappe di Google, con le mie note.</p>"
        f'<ul class="altre">{voci}</ul>'
    )


def costruisci_guida(g: dict, posti: dict, fino_a: int, errori: list[str]) -> tuple[str, int]:
    dove = f"guida {g['chiave']}"
    blocchi = []
    if g.get("sezione"):
        zone: dict[str, list[dict]] = {}
        for pid, p in posti.items():
            if p["sezione"] == g["sezione"] and p["pubblica"] == "sì":
                zone.setdefault(p["zona"], []).append(voce_da_posto({"posto": pid}, posti, errori, dove))
        n = 0
        for zona, voci in zone.items():
            blocchi.append(f'<h2 class="sez">{esc(zona)}</h2><ul class="voci">')
            blocchi.extend(html_voce(v) for v in voci)
            blocchi.append("</ul>")
            n += len(voci)
    else:
        tag = "ol" if g.get("numerata") else "ul"
        voci = [voce_da_posto(v, posti, errori, dove) for v in g["voci"]]
        blocchi.append(f'<{tag} class="voci">')
        blocchi.extend(html_voce(v, presto=bool(v["puntata"]) and v["puntata"] > fino_a) for v in voci)
        blocchi.append(f"</{tag}>")
        n = len(voci)
        if g.get("trucchi"):
            blocchi.append(f'<h2 class="sez">{esc(g["trucchi_titolo"])}</h2><ul class="voci">')
            for t in g["trucchi"]:
                blocchi.append(html_voce(voce_da_posto(t, posti, errori, dove)))
            blocchi.append("</ul>")
    controlla_soldi(g["promessa"], f"{dove} › promessa", errori)
    return "".join(blocchi), n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base", help="indirizzo del sito, senza / finale")
    ap.add_argument("--uscita", type=Path, default=QUI / "sito")
    ap.add_argument("--fino-a", type=int, default=10)
    a = ap.parse_args()
    base = a.base.rstrip("/")
    dati = json.loads(DATI.read_text(encoding="utf-8"))
    posti = leggi_posti()
    elenchi = leggi_elenchi()
    prof, guide = dati["profilo"], dati["guide"]
    errori: list[str] = []

    pagine: dict[str, str] = {}
    conteggi: dict[str, int] = {}
    for g in guide:
        corpo_voci, n = costruisci_guida(g, posti, a.fino_a, errori)
        conteggi[g["chiave"]] = n
        corpo = (
            f'<header><div class="wrap"><a class="su" href="index.html">← UnemployMan</a>'
            f"<h1>{esc(g['titolo'])}</h1><p>{esc(g['promessa'])}</p>"
            f'<span class="chiave">Salvala: è gratis</span>{html_mappa(elenchi.get(g.get("elenco", "")))}</div></header>'
            f'<main><div class="wrap">{corpo_voci}'
            f'<h2 class="sez">Altre guide</h2>{html_altre(guide, g["file"])}'
            f'<h2 class="sez">Seguimi</h2>{html_profili(prof)}</div></main>'
            f'<footer><div class="wrap">Posti girati da me, fatti controllati alla fonte. '
            f"Orari e regole cambiano: ricontrolla prima di partire.</div></footer>"
        )
        pagine[f"{g['file']}.html"] = pagina(f"{g['titolo']} · UnemployMan", g["promessa"], corpo)

    parole = "".join(f"<li><b>{esc(g['chiave'])}</b> {esc(g['titolo'])}</li>" for g in guide)
    bottoni = "".join(
        f'<li><a href="{g["file"]}.html">{esc(g["bottone"])}<span>{esc(g["chiave"])}</span></a></li>' for g in guide
    )
    home = (
        f'<header><div class="wrap"><img src="logo.png" alt="Logo di UnemployMan" width="112" height="112">'
        f"<h1>{esc(prof['nome'])}</h1><p>{esc(prof['riga'])}</p></div></header>"
        f'<main><div class="wrap"><p>{esc(prof["sotto"])}</p>'
        f'<h2 class="sez">Le guide</h2><ul class="altre">{bottoni}</ul>'
        f"{html_mappe(elenchi)}"
        f'<h2 class="sez">Seguimi</h2>{html_profili(prof)}'
        f'<h2 class="sez">Commenta la parola sotto il reel</h2>'
        f"<p>Scrivi la parola nei commenti e ti mando la guida in privato.</p>"
        f'<ul class="parole">{parole}</ul></div></main>'
        f'<footer><div class="wrap">Niente pubblicità, niente tracciamento.</div></footer>'
    )
    pagine["index.html"] = pagina(f"{prof['nome']} · {prof['riga']}", prof["sotto"], home, home=True)

    # messaggi
    invito = dati["invito"]
    controlla_soldi(invito, "invito", errori)
    msg_md = [
        "# Messaggi privati per le parole chiave",
        "",
        (
            f"Generato da `genera.py` con BASE = `{base}`. Si copiano così come sono. "
            "Il «seguimi» è un invito dopo il link, mai una condizione (regola Meta sullo spam)."
        ),
        "",
    ]
    rr_md = [
        "# Risposte rapide (Risposte salvate di Instagram)",
        "",
        (
            "**Dove si inseriscono:** app Instagram › profilo › menu ☰ › *Strumenti e controlli per creator* "
            "(o *per le aziende*) › *Risposte salvate* › **+**: scorciatoia e messaggio, poi ✓. "
            "Serve un account professionale (creator o azienda). Nella chat si scrive la scorciatoia e si tocca "
            "il fumetto blu che compare. Fonte [D]: guide di Later, Planoly, Guiding Tech; "
            "Meta non ha una pagina ufficiale aggiornata: va controllato nell'app."
        ),
        "",
        (
            f"**Limiti:** scorciatoia al massimo {LIMITE_SCORCIATOIA} caratteri [D: guida di terzi]. Per il testo "
            "Meta non dichiara un limite: questi stanno tutti sotto i 400 caratteri."
        ),
        "",
        (
            "**TikTok:** le risposte rapide esistono solo nella *Posta professionale* (Professional Inbox) "
            "e i messaggi automatici nella *Business Suite*, riservati ad account aziendali verificati o con "
            "accesso avanzato, non agli account generici [V ads.tiktok.com, «About automatic messages for TikTok "
            "accounts» e «Access messaging settings from professional inbox»]. Per @unemploy_man su TikTok: "
            "copia e incolla da `messaggi.md`. Il link in biografia su TikTok arriva solo da 1.000 follower."
        ),
        "",
        "| Parola | Scorciatoia | Caratteri |",
        "|---|---|---|",
    ]
    corpi_rr = []
    for g in guide:
        m = dati["messaggi"][g["chiave"]]
        url = f"{base}/{g['file']}.html"
        mappa = elenchi.get(g.get("elenco", ""))
        riga_mappa = f"\n📍 E qui la mappa da salvare in Google Maps: {mappa}" if mappa else ""
        testo = f"{m['saluto']} {url}{riga_mappa}\n{invito}\n{m['domanda']}"
        for campo in ("saluto", "domanda"):
            controlla_soldi(m[campo], f"messaggio {g['chiave']}", errori)
        if len(m["scorciatoia"]) > LIMITE_SCORCIATOIA:
            errori.append(f"scorciatoia «{m['scorciatoia']}» oltre {LIMITE_SCORCIATOIA} caratteri")
        if len(testo) > 400:
            errori.append(f"messaggio {g['chiave']}: {len(testo)} caratteri, oltre 400")
        msg_md += [f"**{g['chiave']}** ({g['titolo']})", "", *testo.split("\n"), ""]
        rr_md.append(f"| {g['chiave']} | {m['scorciatoia']} | {len(testo)} |")
        corpi_rr += [f"**Scorciatoia: {m['scorciatoia']}**", "", *testo.split("\n"), ""]
    for chiave, m in dati.get("solo_mappa", {}).items():
        mappa = elenchi.get(m["elenco"])
        if not mappa:
            errori.append(f"parola {chiave}: elenco «{m['elenco']}» senza link")
            continue
        testo = f"{m['saluto']} {mappa}\n{invito}\n{m['domanda']}"
        for campo in ("saluto", "domanda"):
            controlla_soldi(m[campo], f"messaggio {chiave}", errori)
        if len(m["scorciatoia"]) > LIMITE_SCORCIATOIA:
            errori.append(f"scorciatoia «{m['scorciatoia']}» oltre {LIMITE_SCORCIATOIA} caratteri")
        if len(testo) > 400:
            errori.append(f"messaggio {chiave}: {len(testo)} caratteri, oltre 400")
        msg_md += [f"**{chiave}** ({m['titolo']})", "", *testo.split("\n"), ""]
        rr_md.append(f"| {chiave} | {m['scorciatoia']} | {len(testo)} |")
        corpi_rr += [f"**Scorciatoia: {m['scorciatoia']}**", "", *testo.split("\n"), ""]
    rr_md += ["", *corpi_rr]

    if errori:
        print("ERRORI, niente scritto:", *errori, sep="\n  ", file=sys.stderr)
        return 1

    # scrittura: sito in una cartella temporanea, poi scambio
    tmp = a.uscita.with_name(a.uscita.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for nome, testo in pagine.items():
        (tmp / nome).write_text(testo, encoding="utf-8")
    logo = tmp / "logo.png"
    if shutil.which("sips"):
        subprocess.run(["sips", "-Z", "224", str(LOGO), "--out", str(logo)], check=True, stdout=subprocess.DEVNULL)
    else:
        shutil.copyfile(LOGO, logo)
    if a.uscita.exists():
        shutil.rmtree(a.uscita)
    os.replace(tmp, a.uscita)
    for nome, righe in (("messaggi.md", msg_md), ("risposte_rapide.md", rr_md)):
        dest = QUI / nome
        (QUI / (nome + ".tmp")).write_text("\n".join(righe), encoding="utf-8")
        os.replace(QUI / (nome + ".tmp"), dest)

    print(f"Sito in {a.uscita}: {len(pagine)} pagine")
    for g in guide:
        print(f"  {g['chiave']:<11} {g['file']}.html  {conteggi[g['chiave']]} voci  → {base}/{g['file']}.html")
    print(f"Testi: {QUI / 'messaggi.md'}, {QUI / 'risposte_rapide.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
