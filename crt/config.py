"""Réglages : valeurs par défaut ci-dessous, remplacées par config.json (à la racine du projet) s'il existe.

Seules les clés présentes dans config.json changent : le reste garde sa valeur par défaut.
Les secrets Telegram viennent de config.json ou des variables d'environnement TELEGRAM_TOKEN / TELEGRAM_CHAT_ID.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "config.json"

DEFAUT: dict = {
    # nom affiché -> code Deriv (les marchés de Trenbot + le Bitcoin)
    "marches": {
        "Or": "frxXAUUSD",
        "BTC/USD": "cryBTCUSD",
        "Step Index": "stpRNG",
        "Volatility 10": "R_10", "Volatility 25": "R_25", "Volatility 50": "R_50", "Volatility 75": "R_75",
        "Volatility 100": "R_100",
        "Volatility 10 (1s)": "1HZ10V", "Volatility 15 (1s)": "1HZ15V", "Volatility 25 (1s)": "1HZ25V",
        "Volatility 50 (1s)": "1HZ50V", "Volatility 75 (1s)": "1HZ75V", "Volatility 100 (1s)": "1HZ100V",
    },
    # Marchés qui envoient des signaux Telegram (les autres restent dans le backtest hebdomadaire).
    # Backtest déc. 2025 -> déc. 2026 : seul l'or est positif de façon stable ; BTC/USD est négatif et les indices
    # synthétiques donnent des résultats dispersés autour de zéro (prix générés par algorithme : pas de vraie
    # liquidité). Pour en ajouter un : "signaux_marches": ["Or", "Volatility 10"]. Liste vide = tous.
    "signaux_marches": ["Or"],

    # Couples surveillés : le CRT se lit sur « htf », l'entrée se fait sur « ltf ».
    # Correspondance du PDF CRT (page 10 « Processus HTF to LTF ») : CRT Daily -> entrée 1h (ou 30m),
    # CRT 4H -> entrée 15m. (Le backtest montre qu'une entrée en H4 sur un CRT Daily est trop lente : le prix
    # invalide ou atteint l'objectif avant qu'une cassure de structure H4 apparaisse.)
    # Backtest sur l'or (1 an) : D1 -> H1 positif sur les deux moitiés de l'année ; H4 -> M15 autour de zéro,
    # donc laissé de côté. Pour l'ajouter : {"htf": "H4", "ltf": "M15"}.
    # Correspondances de son PDF (page 10) : CRT Daily -> entrée 1h, CRT 4H -> entrée 15m, CRT 1H -> entrée 5m.
    # CRT 1H -> entrée M5 est codé mais pas encore testé (Deriv limite le téléchargement de l'historique M5) :
    # pour l'activer, ajouter {"htf": "H1", "ltf": "M5"}.
    # Un setup peut avoir ses propres réglages ("reglages", fusionnés avec le reste de la config) : c'est un
    # déclencheur de plus sur les mêmes CRT. Le bot n'envoie qu'un signal par CRT (le premier qui se présente).
    # Le 2e setup : entrée sur l'imbalance de l'impulsion (vidéo SMC), TP sur la liquidité externe, sans killzone ;
    # au backtest il trouve 7 trades de plus par an que la killzone seule, avec le même taux de gagnants.
    "setups": [
        {"htf": "D1", "ltf": "H1"},
        {"htf": "D1", "ltf": "H1", "nom": "imbalance",
         "reglages": {"entree": {"mode": "fvg"}, "gestion": {"tp": "externe"}, "regles": {"killzone": False}}},
        {"htf": "H4", "ltf": "M15"},
    ],

    # Règles de sa méthode. true = obligatoire ; false = seulement affichée dans la checklist du signal (✅ / ❌),
    # qui donne aussi une note de qualité (C, B, A, A+). Backtest sur l'or (resultats/RAPPORT.md) : avec les cinq
    # règles obligatoires il ne reste aucun trade sur un an ; la killzone seule donne la majorité de gagnants, et
    # chaque règle remplie en plus fait monter le taux de gagnants mais réduit fortement le nombre de trades.
    "regles": {
        # 1. la TS réagit sur un niveau clé frais de l'unité du CRT ou de l'unité supérieure : Money Maker Zone /
        #    order block valide (a cassé la structure et laissé une imbalance), ancienne liquidité, MSNR (QM, Classic A/V)
        "niveau_cle": False,
        # 2. premium / discount : vente dans la moitié haute du range, achat dans la moitié basse
        "premium_discount": False,
        # 3. confirmation ltf : prise de liquidité puis impulsion qui casse la structure en laissant une imbalance
        "confirmation_ltf": False,
        # 4. biais top-down : la tendance de l'unité supérieure (W1 pour un CRT D1, D1 pour H4, H4 pour H1) va dans le même sens
        "biais": False,
        # 6. la cassure ltf arrive pendant l'ouverture de Londres (7h-10h UTC) ou de New York (12h-15h UTC)
        "killzone": True,
        # 7. pas de range : pas deux CHoCH d'affilée sur l'unité ltf (vidéo SMC de Casper)
        "pas_de_range": False,
        # 8. pas de poche de liquidité (equal highs / lows non balayés) juste derrière l'entrée (vidéo SMC de Casper)
        "liquidite_contre": False,
    },

    "crt": {
        # "cloture" : la clôture de la bougie qui balaie (TS) revient dans le range de la bougie de référence.
        # "corps"   : tout le corps de la TS (ouverture et clôture) est dans le range (plus strict).
        "regle": "cloture",
        # Nombre de bougies « internes » tolérées entre la bougie de référence et la TS (types de CRT du PDF,
        # page 21 : une grande bougie, quelques petites bougies dedans, puis le balayage). 0 = CRT à 2 bougies.
        "bougies_internes_max": 0,
        # Range minimal de la bougie de référence, en ATR 14 de l'unité htf (0 = aucun minimum).
        "range_min_atr": 0.0,
    },

    "entree": {
        # "ouverture" : entrée à l'ouverture de la 3e bougie (juste après la clôture de la TS), SL au-delà de la TS.
        # "choch"     : au marché, à la clôture de la bougie ltf qui casse la structure (CHoCH) dans le sens du CRT.
        #               Avec un seul TP, c'est elle qui donne le plus de gagnants au backtest.
        # "zone"      : safe entry du livre : après le CHoCH, ordre limite sur la zone ltf qui a fait la cassure,
        #               SL à quelques pips au-delà (SL très serré : meilleur R:R mais moins de gagnants).
        "mode": "choch",
        # Mode zone : prix de l'ordre limite dans la zone ("proximal" = bord le plus proche, "milieu" = 50 %),
        # et durée de validité de l'ordre après la cassure, en bougies htf.
        "zone_entree": "proximal",
        # Mode ote : niveau de Fibonacci de l'ordre limite sur la jambe de cassure (zone OTE : 0,62 - 0,786).
        "ote_niveau": 0.62,
        "validite_zone": 1,
        # SL en mode choch : "ltf" = au-dessus du dernier sommet ltf (ou sous le dernier creux) avant la cassure,
        # "ts" = au-delà de la mèche de la TS (plus large).
        "sl": "ltf",
        "pivot_ltf": 2,               # un sommet ltf est confirmé par N bougies plus basses de chaque côté
        "retro_ltf": None,            # bougies ltf regardées avant la TS (None : une demi-bougie htf, 12 minimum)
        "fenetre": 1,                 # l'entrée doit arriver dans les N bougies htf qui suivent la TS
        "rr_min": 0.5,                # R:R minimal jusqu'au TP (sinon pas de signal)
        "marge_sl_atr": 0.05,         # marge ajoutée au SL, en ATR ltf
    },

    # Confluences (livre « Money Maker » et PDF CRT). Calculées et affichées dans chaque signal ;
    # celles listées dans « obligatoires » sont exigées.
    "filtres": {
        "obligatoires": [],           # parmi : "tendance", "premium_discount", "liquidite"
        "pivot_htf": 2,               # taille des pivots htf (structure, dealing range, liquidité)
        "liquidite_retro": 20,        # bougies htf regardées pour trouver un sommet / creux balayé par la TS
    },

    "gestion": {
        "duree_max": 5,               # bougies htf maximum en position (sortie au prix ensuite)
        # TP unique du signal : "premier" = le premier niveau sur le chemin (liquidité ltf, TP1 du livre),
        # "crm" = le milieu du range (TP1 du PDF CRT).
        "tp": "premier",
        "sortie": "tp",               # gestion résumée par le backtest
    },

    # Spread estimé par marché (unités de prix), compté dans le backtest et le R:R.
    # Marché absent de la liste : spread estimé à « spread_defaut_atr » fois l'ATR médian de l'unité d'entrée.
    "spread": {"frxXAUUSD": 0.4, "cryBTCUSD": 20.0},
    "spread_defaut_atr": 0.03,

    "backtest": {"jours": 730},

    "telegram_token": "",
    "telegram_chat_id": "",
    "alerte_setup": ["D1"],           # unités dont on annonce le CRT dès qu'il se forme (avant l'entrée)
}


def _fusion(base: dict, autre: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in autre.items():
        out[k] = _fusion(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def charger(fichier: Path | None = None, surcharges: dict | None = None) -> dict:
    fichier = FICHIER if fichier is None else Path(fichier)
    cfg = copy.deepcopy(DEFAUT)
    if fichier.exists():
        cfg = _fusion(cfg, json.loads(fichier.read_text(encoding="utf-8")))
    if surcharges:
        cfg = _fusion(cfg, surcharges)
    for cle in ("TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID"):
        if os.environ.get(cle):
            cfg[cle.lower()] = os.environ[cle].strip()
    return cfg
