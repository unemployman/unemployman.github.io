"""Test di dm_auto con risposte API finte. Si lanciano con: python3 -m unittest test_dm_auto (da questa cartella)."""

import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dm_auto as d

ADESSO = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
IO = {"user_id": "111", "username": "unemploy_man"}
MESSAGGI = {"2027": "guida 2027 👉 https://x.io/2027.html", "AI": "guida AI", "COSTA": "guida costa", "LOOP": "loop"}


def ts(ore_fa: float) -> str:
    return (ADESSO - timedelta(hours=ore_fa)).strftime("%Y-%m-%dT%H:%M:%S+0000")


def commento(cid: str, testo: str, ore_fa: float = 1, persona: str = "p1", **extra: Any) -> dict[str, Any]:
    return {
        "id": cid,
        "text": testo,
        "timestamp": ts(ore_fa),
        "username": persona,
        "from": {"id": f"ig{persona}"},
        **extra,
    }


class ApiFinta:
    def __init__(self, commenti: dict[str, list[dict[str, Any]]], errori: dict[str, d.ErroreApi] | None = None):
        self.commenti = commenti
        self.didascalie: dict[str, str] = {}
        self.errori = errori or {}
        self.post_fatti: list[tuple[str, dict[str, Any]]] = []

    def get(self, percorso: str, parametri: dict[str, str]) -> dict[str, Any]:
        if percorso == "me":
            return IO
        if percorso == "111/media":
            return {
                "data": [
                    {
                        "id": m,
                        "media_product_type": "REELS",
                        "permalink": f"https://ig/{m}",
                        "caption": self.didascalie.get(m, ""),
                    }
                    for m in self.commenti
                ]
                + [{"id": "foto", "media_product_type": "FEED"}]
            }
        media = percorso.split("/")[0]
        return {"data": self.commenti[media]}

    def post(self, percorso: str, corpo: dict[str, Any]) -> dict[str, Any]:
        for chiave, err in self.errori.items():
            if chiave in json.dumps(corpo) or chiave == percorso:
                raise err
        self.post_fatti.append((percorso, corpo))
        return {"id": "nuovo"}


def esegui(api: ApiFinta, stato: d.Stato | None = None, prova: bool = False) -> tuple[dict[str, int], d.Stato]:
    stato = stato or d.Stato()
    righe: list[str] = []
    conti = d.giro(api, MESSAGGI, d.Config(), stato, lambda: None, prova, ADESSO, righe.append)
    return conti, stato


class TestParole(unittest.TestCase):
    def t(self, testo: str) -> str | None:
        return d.trova_parola(testo, list(MESSAGGI), {"AI", "COSTA"})

    def test_dentro_frase_e_maiuscole(self) -> None:
        self.assertEqual(self.t("voglio la guida 2027!!"), "2027")
        self.assertEqual(self.t("Loop per favore"), "LOOP")
        self.assertEqual(self.t("#2027"), "2027")

    def test_parola_intera(self) -> None:
        self.assertIsNone(self.t("20271"))
        self.assertIsNone(self.t("loopa"))

    def test_accenti(self) -> None:
        msg = {"PIOGGIA": "x", "THAILANDIA": "y"}
        self.assertEqual(d.trova_parola("thailàndia 🙏", list(msg), set()), "THAILANDIA")
        self.assertEqual(d.trova_parola("PIÓGGIA", list(msg), set()), "PIOGGIA")

    def test_ambigue(self) -> None:
        self.assertIsNone(self.t("grazie ai consigli"))
        self.assertIsNone(self.t("quanto costa?"))
        self.assertIsNone(self.t("mai visto"))
        self.assertEqual(self.t("AI"), "AI")
        self.assertEqual(self.t("ai 🤖"), "AI")
        self.assertEqual(self.t("mandami AI per favore"), "AI")
        self.assertEqual(self.t("Costa!"), "COSTA")

    def test_tutto_maiuscolo_e_numeri(self) -> None:
        self.assertIsNone(self.t("QUANTO COSTA?"))
        self.assertIsNone(d.trova_parola("ci vado nel 2027!", list(MESSAGGI), {"AI", "COSTA", "2027"}))
        self.assertEqual(d.trova_parola("2027 🙏", list(MESSAGGI), {"AI", "COSTA", "2027"}), "2027")

    def test_richieste_dalla_didascalia(self) -> None:
        amb = {"AI", "COSTA", "2027"}
        self.assertEqual(d.trova_parola("ci vado nel 2027!", list(MESSAGGI), amb, None, {"2027"}), "2027")
        self.assertEqual(d.trova_parola("MANDAMI AI", list(MESSAGGI), amb, None, {"AI"}), "AI")

    def test_alias(self) -> None:
        msg = {"THAILANDIA": "y", "PIOGGIA": "z"}
        al = {"TAILANDIA": "THAILANDIA", "PIOGGE": "PIOGGIA"}
        self.assertEqual(d.trova_parola("Tailandia", list(msg), {"THAILANDIA"}, al), "THAILANDIA")
        self.assertIsNone(d.trova_parola("adoro la tailandia", list(msg), {"THAILANDIA"}, al))
        self.assertEqual(d.trova_parola("piogge per favore", list(msg), set(), al), "PIOGGIA")

    def test_firma(self) -> None:
        self.assertEqual(d.testo_privato("ciao", "🤖 auto"), "ciao\n\n🤖 auto")
        self.assertEqual(d.testo_privato("ciao", ""), "ciao")
        lungo = "x" * 990
        self.assertEqual(d.testo_privato(lungo, "🤖 auto"), lungo)

    def test_prima_parola_nel_testo(self) -> None:
        self.assertEqual(self.t("LOOP e poi 2027"), "LOOP")


class TestMessaggi(unittest.TestCase):
    def test_md_del_generatore(self) -> None:
        md = "# titolo\n\nintro\n\n**2027** (Dove andare)\n\nCiao 👉 {BASE}/2027.html\nRiga 2\n\n**LOOP** (Loop)\n\nCiao loop\n"
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "messaggi.md"
            p.write_text(md, encoding="utf-8")
            m = d.leggi_messaggi(p, "https://sito.io/")
            self.assertEqual(m["2027"], "Ciao 👉 https://sito.io/2027.html\nRiga 2")
            self.assertEqual(m["LOOP"], "Ciao loop")
            with self.assertRaises(d.ErroreConfig):
                d.leggi_messaggi(p, None)

    def test_md_vero_se_presente(self) -> None:
        vero = Path(__file__).resolve().parent.parent / "linkinbio" / "messaggi.md"
        if not vero.exists():
            self.skipTest("messaggi.md non ancora scritto")
        m = d.leggi_messaggi(vero, "https://esempio.github.io/guide")
        self.assertTrue({"2027", "PIOGGIA", "AI", "LOOP", "COSTA", "THAILANDIA"} <= set(m))

    def test_json_e_limite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "m.json"
            p.write_text(json.dumps({"_nota": "x", "loop": "ok"}), encoding="utf-8")
            self.assertEqual(d.leggi_messaggi(p, None), {"LOOP": "ok"})
            p.write_text(json.dumps({"loop": "è" * 600}), encoding="utf-8")
            with self.assertRaises(d.ErroreConfig):
                d.leggi_messaggi(p, None)


class TestGiro(unittest.TestCase):
    def test_manda_privato_e_pubblico(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "2027 grazie"), commento("c2", "bellissimo")]})
        api.didascalie["r1"] = "Dove andare nel 2027, puntata 1"
        conti, stato = esegui(api)
        self.assertEqual(conti["inviati"], 1)
        self.assertEqual(
            api.post_fatti[0],
            ("111/messages", {"recipient": {"comment_id": "c1"}, "message": {"text": MESSAGGI["2027"]}}),
        )
        self.assertEqual(api.post_fatti[1][0], "c1/replies")
        self.assertIn("📩", api.post_fatti[1][1]["message"])
        self.assertIn(d.impronta("c", "c1"), stato.fatti)

    def test_didascalia_sblocca_ambigua(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "quanto costa?")], "r2": [commento("c2", "quanto costa?", persona="p2")]})
        api.didascalie["r1"] = "Commenta COSTA e ti mando la guida"
        conti, _ = esegui(api)
        self.assertEqual(conti["inviati"], 1)
        self.assertEqual(api.post_fatti[0][1]["recipient"]["comment_id"], "c1")

    def test_mai_due_volte(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "2027")]})
        _, stato = esegui(api)
        api.post_fatti.clear()
        conti, _ = esegui(api, stato)
        self.assertEqual(api.post_fatti, [])
        self.assertEqual(conti["saltati"], 1)

    def test_stessa_persona_stesso_reel(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "2027"), commento("c2", "2027 ancora", ore_fa=0.5)]})
        conti, _ = esegui(api)
        self.assertEqual(conti["inviati"], 1)

    def test_gia_risposto_a_mano_senza_stato(self) -> None:
        mia = {"id": "r", "text": "eccola", "timestamp": ts(0.5), "user": {"id": "111"}}
        api = ApiFinta({"r1": [commento("c1", "2027", replies={"data": [mia]})]})
        conti, _ = esegui(api)
        self.assertEqual(api.post_fatti, [])
        self.assertEqual(conti["saltati"], 1)

    def test_salta_i_miei_e_i_vecchi(self) -> None:
        mio = {"id": "c9", "text": "Commenta 2027", "timestamp": ts(1), "user": {"id": "111"}}
        api = ApiFinta({"r1": [mio, commento("c8", "2027", ore_fa=24 * 8)]})
        conti, _ = esegui(api)
        self.assertEqual(api.post_fatti, [])
        self.assertEqual(conti["inviati"], 0)

    def test_risposta_in_un_filo(self) -> None:
        figlio = {"id": "c5", "text": "anche io LOOP", "timestamp": ts(1), "username": "anna", "from": {"id": "iga"}}
        api = ApiFinta({"r1": [commento("c4", "bello", replies={"data": [figlio]})]})
        esegui(api)
        self.assertEqual(api.post_fatti[0][1]["recipient"], {"comment_id": "c5"})
        self.assertEqual(api.post_fatti[1][0], "c4/replies")
        self.assertTrue(api.post_fatti[1][1]["message"].startswith("@anna "))

    def test_prova_non_manda(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "2027")]})
        conti, stato = esegui(api, prova=True)
        self.assertEqual(api.post_fatti, [])
        self.assertEqual(conti["inviati"], 1)
        self.assertEqual(stato.fatti, {})

    def test_errore_singolo_conta_tentativi(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "2027")]}, {"c1": d.ErroreApi(400, 10, "no")})
        stato = d.Stato()
        for _ in range(d.MAX_TENTATIVI + 1):
            esegui(api, stato)
        self.assertEqual(stato.falliti[d.impronta("c", "c1")], d.MAX_TENTATIVI)
        self.assertNotIn(d.impronta("c", "c1"), stato.fatti)

    def test_token_scaduto_ferma(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "2027")]}, {"c1": d.ErroreApi(400, 190, "scaduto")})
        with self.assertRaises(d.ErroreApi):
            esegui(api)

    def test_pubblica_fallita_resta_fatto(self) -> None:
        api = ApiFinta({"r1": [commento("c1", "2027")]}, {"c1/replies": d.ErroreApi(400, 100, "no")})
        conti, stato = esegui(api)
        self.assertEqual(conti["inviati"], 1)
        self.assertIn(d.impronta("c", "c1"), stato.fatti)


class TestStato(unittest.TestCase):
    def test_salva_carica_e_pota(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "stato.json"
            s = d.Stato(fatti={"a": "2026-12-27", "vecchio": "2026-10-01"})
            s.salva(p, ADESSO)
            s2 = d.Stato.carica(p)
            self.assertEqual(s2.fatti, {"a": "2026-12-27"})
            self.assertFalse((Path(td) / "stato.tmp").exists())


class TestRinnova(unittest.TestCase):
    def test_scrive_il_secret_senza_stampare(self) -> None:
        chiamate: list[tuple[list[str], bytes]] = []

        def esegui_finto(cmd: list[str], **kw: Any) -> None:
            chiamate.append((cmd, kw["input"]))

        giorni = d.rinnova(
            "vecchio", "marco/guide", lambda: {"access_token": "NUOVO", "expires_in": 5183944}, esegui_finto
        )
        self.assertEqual(giorni, 59)
        self.assertEqual(chiamate, [(["gh", "secret", "set", "IG_TOKEN", "--repo", "marco/guide"], b"NUOVO")])


class TestClient(unittest.TestCase):
    def test_errore_http_diventa_errore_api(self) -> None:
        import io
        import urllib.error

        corpo = json.dumps({"error": {"code": 190, "message": "Error validating access token"}}).encode()
        err = urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(corpo))  # type: ignore[arg-type]
        self.addCleanup(err.close)
        orig = d.urllib.request.urlopen

        def finto(*a: Any, **k: Any) -> Any:
            raise err

        d.urllib.request.urlopen = finto  # type: ignore[assignment]
        try:
            with self.assertRaises(d.ErroreApi) as cm:
                d.ClientGraph("t").get("me", {"fields": "id"})
            self.assertEqual(cm.exception.codice, 190)
        finally:
            d.urllib.request.urlopen = orig  # type: ignore[assignment]


MSG_ERRORI = {"THAILANDIA": "t", "PIOGGIA": "p", "COSTA": "c", "AI": "a", "2027": "x", "LOOP": "l", "CAFFE": "k"}


class ErroriDiBattitura(unittest.TestCase):
    def trova(self, testo: str, richieste: frozenset[str] = frozenset()) -> str | None:
        return d.trova_parola(
            testo, list(MSG_ERRORI), {"AI", "COSTA", "2027", "THAILANDIA", "PIOGGIA"}, None, richieste
        )

    def test_un_errore_passa(self) -> None:
        for testo, atteso in [
            ("thailandai", "THAILANDIA"),
            ("Tahilandia 😍", "THAILANDIA"),
            ("pioggie", "PIOGGIA"),
            ("PIOGIA!!", "PIOGGIA"),
            ("caffeee", "CAFFE"),
            ("cafe", "CAFFE"),
            ("caffè per favore", "CAFFE"),
            ("LOOOOP", "LOOP"),
        ]:
            with self.subTest(testo=testo):
                self.assertEqual(self.trova(testo), atteso)

    def test_ambigue_con_errore_solo_da_sole_o_se_chieste(self) -> None:
        self.assertEqual(self.trova("Costaaa"), "COSTA")
        self.assertIsNone(self.trova("coste"))
        self.assertIsNone(self.trova("costo"))
        self.assertIsNone(self.trova("quanto coste"))
        self.assertEqual(self.trova("me la mandi la pioggie", frozenset({"PIOGGIA"})), "PIOGGIA")
        self.assertIsNone(self.trova("che pioggie ieri"))

    def test_parole_corte_e_numeri_senza_tolleranza(self) -> None:
        for testo in ["loo", "2028", "al", "lupo", "bello", "costo della vita", "posta", "caffr"]:
            with self.subTest(testo=testo):
                self.assertIsNone(self.trova(testo))


if __name__ == "__main__":
    unittest.main()
