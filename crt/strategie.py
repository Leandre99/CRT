"""La stratégie CRT (PDF « CRT » de Civ Money Maker) et ses confluences (livre « How to become a Money Maker »).

1. CRT : la bougie 2 (« TS », celle qui prend la liquidité) dépasse le haut (CRH) ou le bas (CRL) de la bougie de
   référence avec sa MÈCHE, puis clôture à l'intérieur du range. Si son corps clôture au-delà : CRT invalide.
   - balayage du haut -> VENTE vers le milieu (CRM, TP1) puis le bas (CRL, TP2) ;
   - balayage du bas  -> ACHAT vers CRM puis CRH.
   Si l'entrée se fait déjà au-delà du milieu, il n'y a pas de TP1 : on vise directement le TP2.
2. Entrée, après la clôture de la TS :
   - « ouverture » : à l'ouverture de la bougie 3, SL au-delà de la mèche de la TS ;
   - « choch »     : sur l'unité ltf, on attend une cassure de structure dans le sens du trade (safe entry du livre),
                     SL au-dessus du dernier sommet ltf (ou sous le dernier creux).
3. Confluences : tendance htf (loi des 80/20), premium / discount, liquidité externe prise par la TS.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from . import structure as st
from .data import GRAN


@dataclass
class Crt:
    sens: int                  # -1 vente (le haut a été balayé), +1 achat (le bas a été balayé)
    crh: float
    crl: float
    crm: float
    ts_extreme: float          # bout de la mèche de la TS (haut pour une vente, bas pour un achat)
    i_ref: int                 # indices dans le DataFrame htf
    i_ts: int
    epoch_ref: int
    epoch_ts: int
    unite: str
    confluences: dict = field(default_factory=dict)

    @property
    def nom_sens(self) -> str:
        return "VENTE" if self.sens < 0 else "ACHAT"

    @property
    def tp1(self) -> float:
        return self.crm

    @property
    def tp2(self) -> float:
        return self.crl if self.sens < 0 else self.crh


@dataclass
class Entree:
    prix: float
    sl: float
    tp1: float
    tp2: float
    i: int                     # indice de la bougie ltf d'entrée (entrée à sa clôture, ou à son ouverture en mode ouverture)
    epoch: int
    a_la_cloture: bool
    rr1: float
    rr2: float

    def dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ 1. détection du CRT
def detecter_crt(htf: pd.DataFrame, i: int, p: dict, atr_htf: pd.Series | None = None, unite: str = "") -> Crt | None:
    """CRT dont la bougie TS est htf.iloc[i] (bougie terminée), ou None.
    On essaie d'abord la bougie juste avant comme référence, puis plus loin si des bougies internes sont tolérées."""
    regle = p["crt"]["regle"]
    internes = p["crt"]["bougies_internes_max"]
    o, h, l, c = (htf[k].to_numpy() for k in ("open", "high", "low", "close"))
    if i < 1:
        return None
    for j in range(i - 1, max(-1, i - 2 - internes), -1):
        crh, crl = h[j], l[j]
        entre = slice(j + 1, i)
        if (h[entre] > crh).any() or (l[entre] < crl).any():     # une bougie interne sort du range : pas cette référence
            continue
        if p["crt"]["range_min_atr"] and atr_htf is not None:
            if crh - crl < p["crt"]["range_min_atr"] * float(atr_htf.iloc[j]):
                continue
        haut, bas = h[i] > crh, l[i] < crl
        if haut == bas:                     # rien balayé, ou les deux côtés (bougie englobante) : pas de CRT
            continue
        if regle == "corps":
            dedans = crl <= min(o[i], c[i]) and max(o[i], c[i]) <= crh
        else:
            dedans = crl <= c[i] <= crh
        if not dedans:
            continue
        sens = -1 if haut else 1
        return Crt(sens=sens, crh=float(crh), crl=float(crl), crm=float((crh + crl) / 2),
                   ts_extreme=float(h[i] if haut else l[i]), i_ref=j, i_ts=i,
                   epoch_ref=int(htf["epoch"].iloc[j]), epoch_ts=int(htf["epoch"].iloc[i]), unite=unite)
    return None


# ------------------------------------------------------------------ 3. confluences
class ContexteHtf:
    """Calculs htf faits une seule fois (pivots, tendance, ATR) pour tout un DataFrame."""

    def __init__(self, htf: pd.DataFrame, p: dict):
        self.df = htf
        self.n = p["filtres"]["pivot_htf"]
        self.som, self.cre = st.pivots(htf, self.n)
        self.tend = st.tendance(htf, self.n)
        self.atr = st.atr(htf)
        self.retro = p["filtres"]["liquidite_retro"]


def confluences(crt: Crt, ctx: ContexteHtf) -> dict:
    """Ce qui était connu à la clôture de la TS : tendance, position dans le range, liquidité externe."""
    i = crt.i_ts
    t = int(ctx.tend[i])
    rng = st.dealing_range(ctx.df, ctx.som, ctx.cre, ctx.n, i)
    pos = st.position_range(crt.crm, rng) if rng else None
    s, c = st.pivots_connus(ctx.som, ctx.cre, ctx.n, i)
    if crt.sens < 0:
        hauts = ctx.df["high"].to_numpy()
        pris = [k for k in s if crt.i_ref - ctx.retro <= k < crt.i_ref and crt.crh <= hauts[k] < crt.ts_extreme]
    else:
        bas = ctx.df["low"].to_numpy()
        pris = [k for k in c if crt.i_ref - ctx.retro <= k < crt.i_ref and crt.ts_extreme < bas[k] <= crt.crl]
    return {
        "tendance": t == crt.sens,                                   # on trade dans le sens de la tendance htf
        "premium_discount": pos is not None and (pos > 0.5 if crt.sens < 0 else pos < 0.5),
        "liquidite": bool(pris),                                     # la TS a aussi pris un ancien sommet / creux
        "_tendance_htf": t,
        "_position_range": None if pos is None else round(float(pos), 2),
    }


def filtres_ok(conf: dict, obligatoires: list[str]) -> bool:
    return all(conf.get(k) for k in obligatoires)


# ------------------------------------------------------------------ 2. entrée
class ContexteLtf:
    def __init__(self, ltf: pd.DataFrame, p: dict, unite: str):
        self.df = ltf
        self.unite = unite
        self.n = p["entree"]["pivot_ltf"]
        self.som, self.cre = st.pivots(ltf, self.n)
        self.atr = st.atr(ltf)
        self.epochs = ltf["epoch"].to_numpy()
        self.o, self.h, self.l, self.c = (ltf[k].to_numpy() for k in ("open", "high", "low", "close"))


def chercher_entree(crt: Crt, ltf: ContexteLtf, p: dict, spread: float = 0.0) -> tuple[Entree | None, str]:
    """Entrée pour ce CRT sur l'unité ltf (seulement les bougies ltf terminées présentes dans ltf.df).
    Renvoie (entrée, "ok") ou (None, raison) : "attente" si la fenêtre n'est pas finie, sinon la raison du refus."""
    pe = p["entree"]
    g = GRAN[crt.unite]
    debut = crt.epoch_ts + g                                # clôture de la TS = ouverture de la bougie 3
    e = ltf.epochs
    i_debut = int(np.searchsorted(e, debut))
    # Fenêtre comptée en bougies ltf réellement cotées (les week-ends et jours fériés ne la vident pas).
    i_fin = i_debut + pe["fenetre"] * max(1, g // GRAN[ltf.unite]) - 1
    if i_debut >= len(e):
        return None, "attente"
    s = crt.sens
    marge = pe["marge_sl_atr"] * float(ltf.atr.iloc[max(0, i_debut - 1)])

    def valider(prix: float, sl: float, i: int, cloture: bool) -> tuple[Entree | None, str]:
        if (crt.tp2 - prix) * s <= 0:                       # le prix a déjà fait tout le chemin : trop tard
            return None, "rate"
        # Le prix a déjà dépassé le milieu du range (TS qui clôture loin dans le range) : pas de TP1, TP2 seul.
        tp1 = crt.tp1 if (crt.tp1 - prix) * s > 0 else crt.tp2
        risque = (prix - sl) * s
        if not risque > 0:
            return None, "sl_invalide"
        rr1 = ((tp1 - prix) * s - spread) / (risque + spread)
        rr2 = ((crt.tp2 - prix) * s - spread) / (risque + spread)
        if rr2 < pe["rr_min"]:
            return None, "rr_faible"
        return Entree(prix=float(prix), sl=float(sl), tp1=tp1, tp2=crt.tp2, i=i, epoch=int(e[i]),
                      a_la_cloture=cloture, rr1=float(rr1), rr2=float(rr2)), "ok"

    if pe["mode"] == "ouverture":
        return valider(ltf.o[i_debut], crt.ts_extreme - s * marge, i_debut, False)

    # mode choch : structure ltf depuis un peu avant la TS
    i0 = max(0, int(np.searchsorted(e, crt.epoch_ts)) - pe["retro_ltf"])
    n = ltf.n
    dern_cre = dern_som = None                              # indices des derniers creux / sommets ltf confirmés
    for t in range(i0, min(i_fin, len(e) - 1) + 1):
        j = t - n
        if j >= i0:
            if ltf.som[j]:
                dern_som = j
            if ltf.cre[j]:
                dern_cre = j
        if t < i_debut:
            continue
        # le prix repasse au-delà de la mèche de la TS : CRT invalidé ; il atteint le TP2 sans nous : raté
        if (ltf.h[t] > crt.ts_extreme) if s < 0 else (ltf.l[t] < crt.ts_extreme):
            return None, "invalide"
        if (ltf.l[t] <= crt.tp2) if s < 0 else (ltf.h[t] >= crt.tp2):
            return None, "rate"
        # CHoCH : clôture sous le dernier creux (vente) / au-dessus du dernier sommet (achat)
        niveau = dern_cre if s < 0 else dern_som
        if niveau is None:
            continue
        casse = ltf.c[t] < ltf.l[niveau] if s < 0 else ltf.c[t] > ltf.h[niveau]
        if not casse:
            continue
        if pe["sl"] == "ts":
            sl = crt.ts_extreme
        else:
            ref = dern_som if s < 0 else dern_cre             # dernier sommet (vente) / creux (achat) avant la cassure
            k0 = ref if ref is not None else i0
            sl = ltf.h[k0:t + 1].max() if s < 0 else ltf.l[k0:t + 1].min()
        return valider(ltf.c[t], sl + marge if s < 0 else sl - marge, t, True)
    # aucune cassure : fenêtre terminée, ou encore en cours (bot en direct)
    return (None, "pas_de_choch") if i_fin <= len(e) - 1 else (None, "attente")


# ------------------------------------------------------------------ simulation d'un trade (backtest)
GESTIONS = ("tp1", "tp2", "partiel")


def simuler(crt: Crt, ent: Entree, ltf: ContexteLtf, p: dict, spread: float = 0.0) -> dict:
    """Résultat en R (1 R = distance entrée -> SL, spread compris) pour 3 gestions :
    tp1 : tout au TP1 ; tp2 : tout au TP2 ; partiel : moitié au TP1, SL au prix d'entrée, reste au TP2.
    Si le SL et un TP sont touchés dans la même bougie, on compte le SL (prudent). Sortie au prix après duree_max."""
    s = crt.sens
    risque = (ent.prix - ent.sl) * s + spread
    debut = ent.i + 1 if ent.a_la_cloture else ent.i
    fin_epoch = ent.epoch + p["gestion"]["duree_max"] * GRAN[crt.unite]
    i_fin = min(len(ltf.epochs) - 1, int(np.searchsorted(ltf.epochs, fin_epoch)))
    gain = lambda prix: ((prix - ent.prix) * s - spread) / risque   # noqa: E731

    res = {}
    for gest in GESTIONS:
        reste, total, sl, tp1_fait, sortie = 1.0, 0.0, ent.sl, False, None
        for t in range(debut, i_fin + 1):
            hh, ll = ltf.h[t], ltf.l[t]
            touche = (lambda x: hh >= x) if s < 0 else (lambda x: ll <= x)      # prix contre nous
            atteint = (lambda x: ll <= x) if s < 0 else (lambda x: hh >= x)     # prix pour nous
            if touche(sl):
                total += reste * gain(sl)
                reste, sortie = 0.0, "sl" if not tp1_fait else "be"
                break
            if gest == "tp1" and atteint(ent.tp1):
                total, reste, sortie = gain(ent.tp1), 0.0, "tp1"
                break
            if gest == "tp2" and atteint(ent.tp2):
                total, reste, sortie = gain(ent.tp2), 0.0, "tp2"
                break
            if gest == "partiel":
                if not tp1_fait and atteint(ent.tp1):
                    total += 0.5 * gain(ent.tp1)
                    reste, tp1_fait, sl = 0.5, True, ent.prix
                if tp1_fait and atteint(ent.tp2):
                    total += 0.5 * gain(ent.tp2)
                    reste, sortie = 0.0, "tp2"
                    break
        if reste > 0:
            if sortie is None and i_fin >= len(ltf.epochs) - 1 and ltf.epochs[-1] < fin_epoch:
                res[gest] = None                                # pas encore fini (fin des données)
                continue
            total += reste * gain(ltf.c[i_fin])
            sortie = sortie or "temps"
        res[gest] = round(float(total), 4)
        res[f"{gest}_sortie"] = sortie
    return res
