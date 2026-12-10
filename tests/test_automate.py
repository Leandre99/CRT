"""Tests du trading automatique, sans réseau : faux courtier, fausses bougies, faux Telegram."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crt import automate as au  # noqa: E402
from crt.config import charger  # noqa: E402
from crt.execution import ErreurDeriv, taille_position  # noqa: E402

CFG = charger(fichier=Path("/nonexistent"))
T0 = 1_800_000_000


class FauxCourtier:
    def __init__(self, spot=3650.0):
        self.spot, self.ouvertes, self.historique, self.n, self.solde_ = spot, set(), {}, 0, 10_000.0
        self.appels = []

    def compte_id(self):
        return "DOT123"

    def solde(self):
        return self.solde_, "USD"

    def ouvrir(self, sens, sl, tp, risque_pct, signal_prix=None, ecart_max_r=0.5):
        self.appels.append((sens, sl, tp))
        if signal_prix is not None and (self.spot - signal_prix) * sens > ecart_max_r * abs(signal_prix - sl):
            raise ErreurDeriv("le prix est parti trop loin")
        pos = taille_position(sens, self.spot, sl, tp, self.solde_ * risque_pct / 100)
        self.n += 1
        self.ouvertes.add(self.n)
        return {**pos, "contract_id": self.n, "prix": self.spot, "devise": "USD", "solde": self.solde_,
                "achat": pos["mise"]}

    def ouverts(self):
        return set(self.ouvertes)

    def fermes(self, depuis):
        return self.historique


def signal(**k):
    s = {"id": "D1H1_1", "symbole": "frxXAUUSD", "sens": "SELL", "type": "MARKET", "prix": 3650.0, "sl": 3670.0,
         "tp": 3610.0, "emis": T0, "expire": 0, "annule": 0.0, "setup": "CRT D1/H1"}
    s.update(k)
    return s


def bougie(t, h, l):
    return {"epoch": t, "open": (h + l) / 2, "high": h, "low": l, "close": (h + l) / 2}


class TaillePosition(unittest.TestCase):
    def test_perte_au_sl_egale_au_risque(self):
        p = taille_position(-1, 3650, 3670, 3610, risque=100)
        self.assertEqual(p["contrat"], "MULTDOWN")
        self.assertAlmostEqual(p["stop_loss"], 100, delta=0.5)
        self.assertLessEqual(p["stop_loss"], p["mise"])               # le SL arrive avant la coupure de Deriv
        self.assertIn(p["multiplicateur"], (100, 200, 300, 500, 800))
        # 40 $ de gain pour 20 $ de risque : gain net au TP = 2 R moins la commission payée à l'entrée
        self.assertAlmostEqual(p["take_profit"], p["mise"] * p["multiplicateur"] * (40 / 3650 - 0.00012), delta=0.02)
        self.assertGreater(p["take_profit"], 190)
        # perte réelle au SL = mise x multiplicateur x (écart / prix + commission)
        self.assertAlmostEqual(p["mise"] * p["multiplicateur"] * (20 / 3650 + 0.00012), 100, delta=0.5)

    def test_sl_trop_loin_refuse(self):
        with self.assertRaises(ErreurDeriv):
            taille_position(1, 3650, 3600, 3700, risque=100)           # 50 $ > ~36 $ permis par x100

    def test_prix_au_dela_du_sl(self):
        with self.assertRaises(ErreurDeriv):
            taille_position(1, 3650, 3655, 3700, risque=100)


class Automate(unittest.TestCase):
    def setUp(self):
        self.msgs = []
        self.envoyer = self.msgs.append
        self.etat = {"publies": []}
        self.c = FauxCourtier()

    def demarrer(self, t=T0 - 600):
        au.appliquer_commandes(["/démarrer"], self.etat, t, lambda: "", self.envoyer)

    def test_arrete_par_defaut_et_commandes(self):
        self.etat["publies"].append(signal())
        au.traiter_signaux(self.etat, CFG, T0 + 60, self.c, lambda *a: [], self.envoyer)
        self.assertEqual(self.c.appels, [])                            # arrêté : rien
        self.demarrer(T0 + 120)                                        # démarré après le signal : ignoré
        au.traiter_signaux(self.etat, CFG, T0 + 180, self.c, lambda *a: [], self.envoyer)
        self.assertEqual(self.c.appels, [])
        au.appliquer_commandes(["/etat"], self.etat, T0, lambda: "ETAT", self.envoyer)
        self.assertEqual(self.msgs[-1], "ETAT")

    def test_ordre_au_marche_puis_tp(self):
        self.demarrer()
        self.etat["publies"].append(signal())
        au.traiter_signaux(self.etat, CFG, T0 + 120, self.c, lambda *a: [], self.envoyer)
        o = self.etat["ordres"]["D1H1_1"]
        self.assertEqual(o["statut"], "ouvert")
        self.assertIn("PRISE", self.msgs[-1])
        au.traiter_signaux(self.etat, CFG, T0 + 400, self.c, lambda *a: [], self.envoyer)
        self.assertEqual(len(self.c.appels), 1)                        # jamais deux fois
        self.c.ouvertes.clear()
        self.c.historique = {o["contract_id"]: {"achat": o["mise"], "vente": o["mise"] + 200, "fin": T0 + 900}}
        au.suivre_positions(self.etat, self.c, self.envoyer)
        self.assertEqual(self.etat["ordres"]["D1H1_1"]["statut"], "ferme")
        self.assertIn("TP touché", self.msgs[-1])

    def test_signal_trop_ancien_et_prix_parti(self):
        self.demarrer()
        self.etat["publies"].append(signal())
        au.traiter_signaux(self.etat, CFG, T0 + 3600, self.c, lambda *a: [], self.envoyer)
        self.assertEqual(self.etat["ordres"]["D1H1_1"]["statut"], "trop_tard")
        self.etat["publies"].append(signal(id="b", emis=T0 + 3600))
        self.c.spot = 3635                                             # déjà 15 $ dans le sens de la vente (> 0,5 R)
        au.traiter_signaux(self.etat, CFG, T0 + 3700, self.c, lambda *a: [], self.envoyer)
        self.assertEqual(self.etat["ordres"]["b"]["statut"], "saute")

    def test_ordre_limite_touche(self):
        self.demarrer()
        lim = signal(type="LIMIT", prix=3660.0, expire=T0 + 86400, annule=3630.0)
        self.etat["publies"].append(lim)
        m1 = [bougie(T0 + 60 * k, 3652, 3648) for k in range(5)]
        au.traiter_signaux(self.etat, CFG, T0 + 300, self.c, lambda *a: m1, self.envoyer)
        self.assertEqual(self.etat["ordres"]["D1H1_1"]["statut"], "attente")
        m1.append(bougie(T0 + 300, 3661, 3655))                       # le prix remonte jusqu'à l'ordre de vente
        self.c.spot = 3659
        au.traiter_signaux(self.etat, CFG, T0 + 400, self.c, lambda *a: m1, self.envoyer)
        self.assertEqual(self.etat["ordres"]["D1H1_1"]["statut"], "ouvert")

    def test_ordre_limite_annule_puis_expire(self):
        self.demarrer()
        self.etat["publies"] += [signal(id="a", type="LIMIT", prix=3660.0, expire=T0 + 86400, annule=3630.0),
                                 signal(id="b", type="LIMIT", prix=3660.0, expire=T0 + 600, annule=3630.0)]
        m1 = [bougie(T0, 3652, 3629)]                                  # CRM atteint sans revenir sur la zone
        au.traiter_signaux(self.etat, CFG, T0 + 300, self.c, lambda *a: m1, self.envoyer)
        self.assertEqual(self.etat["ordres"]["a"]["statut"], "annule")
        self.assertEqual(self.etat["ordres"]["b"]["statut"], "annule")
        self.etat["publies"].append(signal(id="c", type="LIMIT", prix=3660.0, expire=T0 + 600, annule=3630.0))
        au.traiter_signaux(self.etat, CFG, T0 + 700, self.c, lambda *a: [bougie(T0, 3652, 3640)], self.envoyer)
        self.assertEqual(self.etat["ordres"]["c"]["statut"], "expire")
        self.assertEqual(self.c.appels, [])

    def test_arreter_annule_les_ordres_en_attente(self):
        self.demarrer()
        self.etat["publies"].append(signal(type="LIMIT", prix=3660.0, expire=T0 + 86400, annule=3630.0))
        au.traiter_signaux(self.etat, CFG, T0 + 300, self.c, lambda *a: [bougie(T0, 3652, 3645)], self.envoyer)
        au.appliquer_commandes(["/arreter"], self.etat, T0 + 400, lambda: "", self.envoyer)
        self.assertEqual(self.etat["ordres"]["D1H1_1"]["statut"], "annule_arret")
        self.assertIn("ARRÊTÉ", self.msgs[-1])


if __name__ == "__main__":
    unittest.main()
