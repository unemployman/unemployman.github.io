"""Test del risponditore: python3 -m unittest test_risponditore (dalla cartella dm_auto)."""

import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dm_auto as d
import risponditore as r
from test_dm_auto import ADESSO, ApiFinta, commento


class ScrittoreFinto:
    def __init__(self, esiti: dict[str, dict[str, str] | None]) -> None:
        self.esiti = esiti
        self.chiamate: list[str] = []

    def decidi(self, didascalia: str, commento: str) -> dict[str, str] | None:
        self.chiamate.append(commento)
        return self.esiti.get(commento, {"azione": "ignora", "risposta": "", "motivo": "x"})


def esegui(
    api: ApiFinta, scrittore: ScrittoreFinto, pubblica: bool, stato: r.StatoRisposte | None = None, **cfg: Any
) -> tuple[dict[str, int], r.StatoRisposte, list[str]]:
    stato = stato or r.StatoRisposte()
    righe: list[str] = []
    conti = r.giro_risposte(
        api, scrittore, ["LOOP"], d.Config(), r.ConfigRisposte(**cfg), stato, pubblica, ADESSO, righe.append
    )
    return conti, stato, righe


SI = {"azione": "rispondi", "risposta": "Grazie, posto pazzesco davvero 🙌", "motivo": "complimento"}


class Risponditore(unittest.TestCase):
    def test_bozza_non_pubblica(self) -> None:
        api = ApiFinta({"m1": [commento("c1", "che meraviglia")]})
        conti, stato, righe = esegui(api, ScrittoreFinto({"che meraviglia": SI}), pubblica=False)
        self.assertEqual(conti["bozze"], 1)
        self.assertEqual(api.post_fatti, [])
        self.assertEqual(len(stato.visti), 1)
        self.assertIn("[bozza]", righe[0])

    def test_attivo_pubblica_sotto_il_commento(self) -> None:
        api = ApiFinta({"m1": [commento("c1", "che meraviglia")]})
        conti, _, _ = esegui(api, ScrittoreFinto({"che meraviglia": SI}), pubblica=True)
        self.assertEqual(conti["risposti"], 1)
        self.assertEqual(api.post_fatti, [("c1/replies", {"message": SI["risposta"]})])

    def test_salta_parole_chiave_miei_e_gia_visti(self) -> None:
        api = ApiFinta(
            {"m1": [commento("c1", "loop"), commento("c2", "bello", persona="unemploy_man"), commento("c3", "wow")]}
        )
        stato = r.StatoRisposte({d.impronta("r", "c3"): "2026-12-29"})
        scr = ScrittoreFinto({})
        conti, _, _ = esegui(api, scr, pubblica=True, stato=stato)
        self.assertEqual(scr.chiamate, [])
        self.assertEqual(conti["valutati"], 0)

    def test_controllo_scarta_link_e_prezzi(self) -> None:
        for testo in ("Costa 20 euro", "guarda www.sito.it", "x" * 300):
            esito = r.valida({"azione": "rispondi", "risposta": testo, "motivo": ""})
            self.assertEqual(esito and esito["azione"], "lascia_a_marco", testo)

    def test_tetto_per_giro(self) -> None:
        api = ApiFinta({"m1": [commento(f"c{i}", f"bello {i}") for i in range(5)]})
        conti, _, _ = esegui(api, ScrittoreFinto({}), pubblica=True, max_per_giro=2)
        self.assertEqual(conti["valutati"], 2)

    def test_esito_illeggibile_si_riprova(self) -> None:
        api = ApiFinta({"m1": [commento("c1", "ciao")]})
        _, stato, _ = esegui(api, ScrittoreFinto({"ciao": None}), pubblica=True)
        self.assertEqual(stato.visti, {})


if __name__ == "__main__":
    _ = datetime.now(UTC)
    unittest.main()
