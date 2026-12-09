"""Tests : python -m unittest discover tests  (ou python -m pytest tests)"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crt.config import _fusion, charger  # noqa: E402
from crt.data import regrouper  # noqa: E402
from crt.strategie import ContexteLtf, Crt, Entree, chercher_entree, detecter_crt, simuler  # noqa: E402
from crt.structure import pivots, tendance  # noqa: E402

D1, H1 = 86400, 3600


def bougies(ohlc: list[tuple], g: int = D1, t0: int = 1_700_006_400) -> pd.DataFrame:
    t0 = t0 - t0 % g
    return pd.DataFrame([{"epoch": t0 + k * g, "open": o, "high": h, "low": l, "close": c}
                         for k, (o, h, l, c) in enumerate(ohlc)])


# règles de confirmation désactivées : chaque test vérifie un mécanisme à la fois
P = charger(fichier=Path("/nonexistent"), surcharges={"regles": {k: False for k in
            ("niveau_cle", "premium_discount", "confirmation_ltf", "biais", "killzone", "pas_de_range",
             "liquidite_contre")}})


class DetectionCrt(unittest.TestCase):
    """Les 4 cas du PDF (page 5 « Valid / Invalid CRT »)."""

    def test_balayage_du_haut_cloture_dedans_valide(self):
        df = bougies([(100, 110, 90, 108), (106, 113, 104, 105)])
        c = detecter_crt(df, 1, P, unite="D1")
        self.assertIsNotNone(c)
        self.assertEqual(c.sens, -1)
        self.assertEqual((c.crh, c.crl, c.crm, c.ts_extreme), (110, 90, 100, 113))

    def test_corps_au_dessus_invalide(self):
        df = bougies([(100, 110, 90, 108), (109, 115, 108, 112)])
        self.assertIsNone(detecter_crt(df, 1, P, unite="D1"))

    def test_balayage_du_bas_valide(self):
        df = bougies([(108, 110, 90, 92), (93, 95, 87, 94)])
        c = detecter_crt(df, 1, P, unite="D1")
        self.assertEqual((c.sens, c.ts_extreme), (1, 87))

    def test_corps_sous_le_bas_invalide(self):
        df = bougies([(108, 110, 90, 92), (91, 93, 85, 88)])
        self.assertIsNone(detecter_crt(df, 1, P, unite="D1"))

    def test_bougie_englobante_ignoree(self):
        df = bougies([(100, 110, 90, 100), (100, 115, 85, 101)])
        self.assertIsNone(detecter_crt(df, 1, P, unite="D1"))

    def test_regle_corps_plus_stricte(self):
        # ouverture au-dessus du CRH (gap), clôture dedans : valide en "cloture", invalide en "corps"
        df = bougies([(100, 110, 90, 108), (111, 113, 104, 105)])
        self.assertIsNotNone(detecter_crt(df, 1, P, unite="D1"))
        self.assertIsNone(detecter_crt(df, 1, _fusion(P, {"crt": {"regle": "corps"}}), unite="D1"))

    def test_bougies_internes(self):
        # grande bougie 90-110, deux petites bougies dedans, puis la TS balaie 110 et clôture à 109 :
        # au-dessus du range des deux petites (95-108 et 96-104), donc CRT seulement avec la grande bougie en référence
        df = bougies([(100, 110, 90, 105), (105, 108, 95, 100), (100, 104, 96, 102), (102, 114, 101, 109)])
        self.assertIsNone(detecter_crt(df, 3, _fusion(P, {"crt": {"bougies_internes_max": 0}}), unite="D1"))
        c = detecter_crt(df, 3, _fusion(P, {"crt": {"bougies_internes_max": 3}}), unite="D1")
        self.assertEqual((c.i_ref, c.crh, c.crl, c.sens), (0, 110, 90, -1))


class Structure(unittest.TestCase):
    def test_pivots(self):
        df = bougies([(1, 2, 0, 1), (1, 3, 0, 1), (1, 5, 1, 1), (1, 3, 0, 1), (1, 2, -1, 1)], g=H1)
        som, cre = pivots(df, 2)
        self.assertTrue(som[2])
        self.assertFalse(som.sum() > 1)

    def test_tendance_bos(self):
        haut = [(10, 11, 9, 10), (10, 12, 9, 11), (11, 15, 10, 14), (14, 14, 11, 12), (12, 13, 10, 11),
                (11, 12, 10, 11), (11, 17, 11, 16)]               # clôture 16 > sommet 15 : BOS haussier
        t = tendance(bougies(haut, g=H1), 2)
        self.assertEqual(t[-1], 1)
        self.assertEqual(t[-2], 0)


class EntreeEtSimulation(unittest.TestCase):
    def _crt(self, t0):
        return Crt(sens=-1, crh=110, crl=90, crm=100, ts_extreme=113, i_ref=0, i_ts=1,
                   epoch_ref=t0, epoch_ts=t0 + D1, unite="D1")

    def test_entree_choch_vente(self):
        t0 = 1_700_006_400 - 1_700_006_400 % D1
        ts = [(105, 107, 104, 106)] * 6 + [(106, 108, 105, 107), (107, 113, 106, 108), (108, 109, 104, 105),
                                           (105, 106, 103, 104)] + [(104, 106, 103.5, 105)] * 14
        apres = [(105, 108, 104.5, 107), (107, 108.5, 106, 106.5), (106.5, 107, 105, 105.5),
                 (105.5, 106, 102, 102.5), (102.5, 103, 99, 99.5)] + [(99.5, 100, 95, 96)] * 19
        ltf = bougies(ts + apres, g=H1, t0=t0 + D1 - 0)
        ltf["epoch"] = t0 + D1 + np.arange(len(ltf)) * H1
        p = _fusion(P, {"entree": {"rr_min": 0.0, "mode": "choch"}})
        ent, raison = chercher_entree(self._crt(t0), ContexteLtf(ltf, p, "H1"), p)
        self.assertEqual(raison, "ok", raison)
        self.assertLess(ent.prix, 105)                     # entrée à la clôture de la bougie de cassure
        self.assertGreater(ent.sl, ent.prix)
        self.assertEqual([n for n, _ in ent.cibles][-2:], ["CRM", "CRL"])
        self.assertEqual((ent.cibles[-2][1], ent.cibles[-1][1]), (100, 90))
        self.assertFalse(ent.limite)

    def test_entree_zone_ordre_limite(self):
        t0 = 1_700_006_400 - 1_700_006_400 % D1
        ts = [(105, 107, 104, 106)] * 6 + [(106, 108, 105, 107), (107, 113, 106, 108), (108, 109, 104, 105),
                                           (105, 106, 103, 104)] + [(104, 106, 103.5, 105)] * 14
        apres = [(105, 108, 104.5, 107), (107, 108.5, 106, 106.5), (106.5, 107, 105, 105.5),
                 (105.5, 106, 102, 102.5), (102.5, 103, 99, 99.5)] + [(99.5, 100, 95, 96)] * 19
        ltf = bougies(ts + apres, g=H1)
        ltf["epoch"] = t0 + D1 + np.arange(len(ltf)) * H1
        p = _fusion(P, {"entree": {"rr_min": 0.0, "mode": "zone"}})
        ent, raison = chercher_entree(self._crt(t0), ContexteLtf(ltf, p, "H1"), p)
        self.assertEqual(raison, "ok", raison)
        self.assertTrue(ent.limite)
        self.assertGreater(ent.prix, 103)                 # ordre au-dessus du prix de la cassure (meilleur prix de vente)
        self.assertGreater(ent.sl, ent.zone[1] - 1e-9)    # SL au-delà de la zone
        self.assertIsNotNone(ent.expire)

    def test_entree_ote(self):
        t0 = 1_700_006_400 - 1_700_006_400 % D1
        ts = [(105, 107, 104, 106)] * 6 + [(106, 108, 105, 107), (107, 113, 106, 108), (108, 109, 104, 105),
                                           (105, 106, 103, 104)] + [(104, 106, 103.5, 105)] * 14
        apres = [(105, 108, 104.5, 107), (107, 108.5, 106, 106.5), (106.5, 107, 105, 105.5),
                 (105.5, 106, 102, 102.5), (102.5, 103, 99, 99.5)] + [(99.5, 100, 95, 96)] * 19
        ltf = bougies(ts + apres, g=H1)
        ltf["epoch"] = t0 + D1 + np.arange(len(ltf)) * H1
        p = _fusion(P, {"entree": {"rr_min": 0.0, "mode": "ote", "ote_niveau": 0.62, "marge_sl_atr": 0.0}})
        ent, raison = chercher_entree(self._crt(t0), ContexteLtf(ltf, p, "H1"), p)
        self.assertEqual(raison, "ok", raison)
        self.assertTrue(ent.limite)
        # jambe : sommet ent.sl, bout de la jambe = cible de liquidité ; ordre à 62 % du retracement
        bas = ent.cibles[0][1]
        self.assertAlmostEqual(ent.prix, bas + 0.62 * (ent.sl - bas))

    def test_invalide_si_le_prix_repasse_la_meche(self):
        t0 = 1_700_006_400 - 1_700_006_400 % D1
        ltf = bougies([(105, 107, 104, 106)] * 24 + [(106, 114, 105, 113)] + [(113, 114, 112, 113)] * 23,
                      g=H1, t0=t0 + D1)
        ltf["epoch"] = t0 + D1 + np.arange(len(ltf)) * H1
        ent, raison = chercher_entree(self._crt(t0), ContexteLtf(ltf, P, "H1"), P)
        self.assertEqual((ent, raison), (None, "invalide"))

    def test_simulation_cibles_et_echelle(self):
        ltf = bougies([(105, 105, 105, 105), (105, 106, 99, 100), (100, 101, 89, 90)], g=H1, t0=0)
        cl = ContexteLtf(ltf, P, "H1")
        crt = self._crt(-D1 * 2)
        ent = Entree(prix=105, sl=107, cibles=[("CRM", 100.0), ("CRL", 90.0)], i=0, epoch=0, rr=[2.5, 7.5])
        r = simuler(crt, ent, cl, P, spread=0.0)
        self.assertAlmostEqual(r["tp1"], 2.5)
        self.assertAlmostEqual(r["tp2"], 7.5)
        self.assertAlmostEqual(r["tp3"], 7.5)                  # moins de 3 cibles : la dernière
        self.assertAlmostEqual(r["fin_range"], 7.5)
        self.assertAlmostEqual(r["echelle"], 0.5 * 2.5 + 0.5 * 7.5)
        ltf2 = bougies([(105, 105, 105, 105), (105, 108, 99, 100)], g=H1, t0=0)     # SL et TP1 même bougie
        self.assertEqual(simuler(crt, ent, ContexteLtf(ltf2, P, "H1"), P)["tp1"], -1.0)

    def test_ordre_limite_non_declenche(self):
        ltf = bougies([(100, 100, 100, 100), (100, 101, 97, 98), (98, 99, 95, 96)], g=H1, t0=0)
        crt = self._crt(-D1 * 2)
        ent = Entree(prix=103, sl=104, cibles=[("CRM", 100.0), ("CRL", 90.0)], i=0, epoch=0, limite=True,
                     expire=10 * H1, zone=(103, 104), rr=[3.0, 13.0])
        self.assertEqual(simuler(crt, ent, ContexteLtf(ltf, P, "H1"), P), {"declenche": False})


class Niveaux(unittest.TestCase):
    def test_zone_de_vente_valide_et_touchee(self):
        from crt import niveaux as nv
        # creux à 97, montée jusqu'au sommet 120, puis chute avec imbalance qui clôture sous 97 (cassure de structure)
        ohlc = [(100, 101, 99, 100), (100, 102, 99.5, 101), (101, 101.5, 97, 98), (98, 103, 98, 102),
                (102, 106, 101, 105), (105, 112, 104, 111), (111, 120, 110, 113), (113, 114, 108, 109),
                (109, 109.5, 100, 101), (101, 102, 95, 96), (96, 98, 94, 97), (97, 99, 96, 98),
                (98, 100, 97, 99), (99, 101, 98, 100)]
        df = bougies(ohlc, g=H1, t0=0)
        zones = [z for z in nv.zones_mmz(df, 2, H1) if z.sens == -1]
        self.assertTrue(zones)
        z = zones[0]
        self.assertEqual((z.bas, z.haut), (110, 120))       # de la bougie qui manipule jusqu'au sommet
        # une TS qui monte dans la zone et clôture dessous la touche ; si la zone a déjà été touchée, plus fraîche
        t = nv.touches(zones, -1, 112, 103, int(df.epoch.iloc[-1]) + H1, df, 10 ** 9)
        self.assertEqual(len(t), 1)

    def test_qm_de_vente(self):
        from crt import niveaux as nv
        ohlc = [(100, 101, 99, 100), (100, 103, 99, 102), (102, 110, 101, 108), (108, 109, 104, 105),
                (105, 106, 100, 101), (101, 102, 98, 100), (100, 104, 99, 103), (103, 107, 102, 106),
                (106, 115, 105, 112), (112, 113, 107, 108), (108, 109, 103, 104), (104, 105, 96, 97),
                (97, 98, 95, 96), (96, 97, 94, 95)]
        qm = [x for x in nv.msnr(bougies(ohlc, g=H1, t0=0), 2, H1) if x.type == "qm" and x.sens == -1]
        self.assertTrue(qm)
        self.assertEqual(qm[0].haut, 110)                    # niveau du premier haut (épaule gauche)


class Donnees(unittest.TestCase):
    def test_semaines_du_lundi(self):
        # 14 jours à partir d'un lundi (2025-12-01) : deux bougies W1 qui commencent un lundi
        df = bougies([(1, 2, 0, 1)] * 14, g=D1, t0=1_764_547_200)
        w = regrouper(df, "W1")
        self.assertEqual(len(w), 2)
        self.assertEqual(pd.to_datetime(w["epoch"][0], unit="s").dayofweek, 0)

    def test_regrouper(self):
        df = bougies([(1, 2, 0, 1.5), (1.5, 3, 1, 2), (2, 2.5, 0.5, 1)] * 8, g=H1, t0=0)
        d = regrouper(df, "D1")
        self.assertEqual(len(d), 1)
        self.assertEqual((d["open"][0], d["high"][0], d["low"][0], d["close"][0]), (1, 3, 0, 1))


if __name__ == "__main__":
    unittest.main()
