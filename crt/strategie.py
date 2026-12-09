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

import dataclasses
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from . import structure as st
from .data import GRAN, GRAN_TOUTES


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
    cible_htf: float | None = None     # liquidité htf au-delà du range (TP lointain), remplie par confluences()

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
    cibles: list                 # [(nom, prix)] du TP le plus proche au plus loin
    i: int                       # indice ltf de la bougie du signal (cassure de structure, ou ouverture de la bougie 3)
    epoch: int
    limite: bool = False         # True : ordre limite sur la zone (à placer) ; False : entrée au marché
    a_la_cloture: bool = True    # entrée au marché à la clôture de la bougie i (sinon à son ouverture)
    expire: int | None = None    # ordre limite annulé après cet epoch
    zone: tuple | None = None    # (bas, haut) de la zone d'entrée ltf
    rr: list = field(default_factory=list)   # R:R de chaque cible
    confirmation_ltf: bool = False   # prise de liquidité + impulsion avec imbalance avant la cassure
    poche_contre: bool = False   # equal highs / lows pas encore balayés juste derrière l'entrée
    range_ltf: bool = False      # deux CHoCH d'affilée sur l'unité ltf (marché en range)
    tp: float | None = None      # le TP unique du signal
    tp_nom: str = ""
    rr_tp: float = 0.0

    @property
    def tp1(self) -> float:
        return self.cibles[0][1]

    @property
    def tp2(self) -> float:
        return self.cibles[-1][1]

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
SUPERIEURE = {"D1": "W1", "H4": "D1", "H1": "H4", "M15": "H1"}    # unité au-dessus de celle du CRT (biais, niveaux)


class ContexteHtf:
    """Calculs htf faits une seule fois pour tout un DataFrame : pivots, tendance, ATR, niveaux clés.
    `sup` : bougies de l'unité supérieure (W1 pour un CRT D1...), pour le biais top-down et ses niveaux clés."""

    def __init__(self, htf: pd.DataFrame, p: dict, unite: str = "", sup: pd.DataFrame | None = None):
        from . import niveaux as nv

        self.df = htf
        self.unite = unite
        self.n = p["filtres"]["pivot_htf"]
        self.som, self.cre = st.pivots(htf, self.n)
        self.tend = st.tendance(htf, self.n)
        self.atr = st.atr(htf)
        self.retro = p["filtres"]["liquidite_retro"]
        g = GRAN.get(unite, 0)
        self.niveaux = nv.tous(htf, self.n, g) if g else []
        self.sup = sup
        self.tend_sup = None
        if sup is not None and len(sup) > 10 and unite in SUPERIEURE:
            gs = GRAN_TOUTES[SUPERIEURE[unite]]
            self.tend_sup = st.tendance(sup, self.n)
            self.fin_sup = sup["epoch"].to_numpy() + gs
            self.niveaux += [dataclasses.replace(x, detail=f"{x.detail} {SUPERIEURE[unite]}")
                             for x in nv.tous(sup, self.n, gs)]


def confluences(crt: Crt, ctx: ContexteHtf) -> dict:
    """Ce qui était connu à la clôture de la TS : niveaux clés touchés, biais, tendance, premium / discount, liquidité."""
    from . import niveaux as nv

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
    # liquidité htf au-delà du range : le plus proche des anciens creux (vente) / sommets (achat) déjà confirmés
    if crt.sens < 0:
        lows = ctx.df["low"].to_numpy()
        au_dela = [lows[k] for k in c if crt.i_ref - ctx.retro <= k < crt.i_ref and lows[k] < crt.crl]
        crt.cible_htf = float(max(au_dela)) if au_dela else None
    else:
        highs = ctx.df["high"].to_numpy()
        au_dela = [highs[k] for k in s if crt.i_ref - ctx.retro <= k < crt.i_ref and highs[k] > crt.crh]
        crt.cible_htf = float(min(au_dela)) if au_dela else None
    # niveaux clés frais touchés par la TS (unité du CRT et unité supérieure)
    g = GRAN.get(crt.unite, 0)
    tc = float(ctx.df["close"].iloc[i])
    touches = nv.touches(ctx.niveaux, crt.sens, crt.ts_extreme, tc, crt.epoch_ts, ctx.df,
                         retro_epochs=ctx.retro * 5 * g) if g else []
    # biais top-down : tendance de l'unité supérieure, d'après ses bougies terminées avant la clôture de la TS
    biais = 0
    if ctx.tend_sup is not None:
        k = int(np.searchsorted(ctx.fin_sup, crt.epoch_ts + g, side="right")) - 1
        biais = int(ctx.tend_sup[k]) if k >= 0 else 0
    return {
        "niveau_cle": bool(touches),                                 # la TS a réagi sur un niveau clé frais
        "biais": biais == crt.sens,                                  # unité supérieure dans le même sens
        "tendance": t == crt.sens,                                   # tendance de l'unité du CRT dans le même sens
        "premium_discount": pos is not None and (pos > 0.5 if crt.sens < 0 else pos < 0.5),
        "liquidite": bool(pris),                                     # la TS a aussi pris un ancien sommet / creux
        "_niveaux": sorted({x.detail for x in touches}),
        "_tendance_htf": t,
        "_biais_sup": biais,
        "_position_range": None if pos is None else round(float(pos), 2),
    }


def filtres_ok(conf: dict, obligatoires: list[str]) -> bool:
    return all(conf.get(k) for k in obligatoires)


REGLES_HTF = ("niveau_cle", "premium_discount", "biais")     # règles vérifiées à la clôture de la TS
QUALITE = ("biais", "confirmation_ltf", "niveau_cle", "premium_discount")   # checklist affichée dans chaque signal


def note(conf: dict, ent: "Entree") -> tuple[int, str]:
    """Nombre de règles de la checklist remplies, et la note qui va avec."""
    n = sum(bool(conf.get(k)) for k in QUALITE if k != "confirmation_ltf") + int(bool(ent.confirmation_ltf))
    return n, {0: "C", 1: "B", 2: "A"}.get(n, "A+")


def regles_htf_ok(conf: dict, p: dict) -> bool:
    r = p["regles"]
    return all(conf.get(k) for k in REGLES_HTF if r.get(k))


# ------------------------------------------------------------------ 2. entrée
KILLZONES_UTC = ((7, 10), (12, 15))          # ouverture de Londres, ouverture de New York (heures UTC, approximatives)


def en_killzone(epoch: int) -> bool:
    h = (int(epoch) // 3600) % 24
    return any(a <= h < b for a, b in KILLZONES_UTC)


class ContexteLtf:
    def __init__(self, ltf: pd.DataFrame, p: dict, unite: str):
        self.df = ltf
        self.unite = unite
        self.n = p["entree"]["pivot_ltf"]
        self.som, self.cre = st.pivots(ltf, self.n)
        self.atr = st.atr(ltf)
        self.tend = st.tendance(ltf, self.n)
        self.epochs = ltf["epoch"].to_numpy()
        self.o, self.h, self.l, self.c = (ltf[k].to_numpy() for k in ("open", "high", "low", "close"))


def spread_pour(code: str, p: dict, ltf: ContexteLtf) -> float:
    """Spread du marché : valeur de config, sinon une fraction de l'ATR médian de l'unité d'entrée."""
    if code in p["spread"]:
        return float(p["spread"][code])
    return float(p.get("spread_defaut_atr", 0.0) * np.nanmedian(ltf.atr.to_numpy()[-500:]))


def _cibles(crt: Crt, prix: float, risque: float, liq: float | None, ltf_u: str, extra: list | None = None) -> list:
    """TP posés sur des niveaux du graphique, du plus proche au plus loin, au-delà du prix d'entrée."""
    s = crt.sens
    fin = "CRL" if s < 0 else "CRH"
    brutes = [(f"liquidité {ltf_u}", liq), ("CRM", crt.crm), (fin, crt.tp2),
              (f"liquidité {crt.unite}", crt.cible_htf)] + list(extra or [])
    out = []
    for nom, niv in sorted(((n, v) for n, v in brutes if v is not None and (v - prix) * s > 0),
                           key=lambda x: (x[1] - prix) * s):
        if out and abs(niv - out[-1][1]) < 0.15 * risque:      # deux niveaux presque confondus : on garde le plus loin
            garde = nom if nom in ("CRM", fin) or out[-1][0] not in ("CRM", fin) else out[-1][0]
            out[-1] = (garde, niv)
            continue
        out.append((nom, float(niv)))
    return out


def liquidite_externe(ltf: "ContexteLtf", s: int, i: int, prix: float, retro: int) -> tuple[float | None, float | None]:
    """Vidéo SMC : (liquidité externe, equal highs/lows) au-delà du prix, dans le sens du trade.
    Liquidité externe : le plus proche des anciens creux (vente) / sommets (achat) pas encore balayés.
    Equal lows / highs : deux de ces creux (sommets) au même niveau, à 0,1 ATR près."""
    n = ltf.n
    piv = ltf.cre if s < 0 else ltf.som
    niv = []
    for q in range(max(0, i - retro), i - n + 1):
        if not piv[q]:
            continue
        v = ltf.l[q] if s < 0 else ltf.h[q]
        apres = ltf.l[q + 1:i + 1].min() if s < 0 else ltf.h[q + 1:i + 1].max()
        if ((apres > v) if s < 0 else (apres < v)) and (v - prix) * s > 0:
            niv.append(float(v))
    if not niv:
        return None, None
    niv.sort(key=lambda v: (v - prix) * s)
    atr = float(ltf.atr.iloc[i])
    egaux = [b for a, b in zip(niv, niv[1:]) if abs(a - b) <= 0.1 * atr]
    return niv[0], (egaux[0] if egaux else None)


def chercher_entree(crt: Crt, ltf: ContexteLtf, p: dict, spread: float = 0.0) -> tuple[Entree | None, str]:
    """Entrée pour ce CRT sur l'unité ltf (seulement les bougies ltf terminées présentes dans ltf.df).
    Renvoie (entrée, "ok") ou (None, raison) : "attente" si la fenêtre n'est pas finie, sinon la raison du refus.

    Modes (config entree.mode) :
      ouverture : au marché à l'ouverture de la bougie 3, SL au-delà de la mèche de la TS (PDF CRT page 7) ;
      choch     : au marché à la clôture de la bougie qui casse la structure ltf, SL au-dessus du sommet de la jambe ;
      zone      : safe entry du livre : après la cassure, ordre limite sur la zone ltf (bougie qui a manipulé / pris la
                  liquidité au sommet de la jambe), SL à quelques pips au-delà de la zone."""
    pe = p["entree"]
    g = GRAN[crt.unite]
    ratio = max(1, g // GRAN[ltf.unite])
    debut = crt.epoch_ts + g                                # clôture de la TS = ouverture de la bougie 3
    e = ltf.epochs
    i_debut = int(np.searchsorted(e, debut))
    # Fenêtre comptée en bougies ltf réellement cotées (les week-ends et jours fériés ne la vident pas).
    i_fin = i_debut + pe["fenetre"] * ratio - 1
    if i_debut >= len(e):
        return None, "attente"
    s = crt.sens
    marge = pe["marge_sl_atr"] * float(ltf.atr.iloc[max(0, i_debut - 1)])

    def valider(prix, sl, i, liq=None, **kw) -> tuple[Entree | None, str]:
        if (crt.tp2 - prix) * s <= 0:                       # le prix a déjà fait tout le chemin : trop tard
            return None, "rate"
        risque = (prix - sl) * s
        if not risque > 0:
            return None, "sl_invalide"
        ext, egal = liquidite_externe(ltf, s, i, prix, 3 * ratio)
        extra = [(f"liquidité externe {ltf.unite}", ext), (f"equal {'lows' if s < 0 else 'highs'} {ltf.unite}", egal)]
        cibles = _cibles(crt, prix, risque, liq, ltf.unite, extra)
        if not cibles:
            return None, "rate"
        rr = [((v - prix) * s - spread) / (risque + spread) for _, v in cibles]
        # TP unique : "premier" (premier niveau sur le chemin), "crm" (milieu du range, TP1 du PDF CRT),
        # "externe" (liquidité externe ltf) ou "egaux" (equal lows / highs) - vidéo SMC
        noms = [nom for nom, _ in cibles]
        fin = "CRL" if s < 0 else "CRH"
        base = [j for j, nom in enumerate(noms) if not nom.startswith(("liquidité externe", "equal"))]

        def indice(prefixe: str) -> int | None:
            return next((j for j, nom in enumerate(noms) if nom.startswith(prefixe)), None)

        choix = p["gestion"]["tp"]
        if choix == "externe":
            k = indice("liquidité externe")
        elif choix == "egaux":
            k = indice("equal")
        elif choix == "crm":
            k = indice("CRM")
            k = indice(fin) if k is None else k                 # prix déjà au-delà du milieu : bout du range
        else:
            k = base[0] if base else None
        if k is None:                                           # cible demandée absente : premier niveau habituel
            k = base[0] if base else 0
        if rr[k] < pe["rr_min"]:
            return None, "rr_faible"
        return Entree(prix=float(prix), sl=float(sl), cibles=cibles, i=i, epoch=int(e[i]),
                      rr=[round(float(x), 2) for x in rr], tp=cibles[k][1], tp_nom=cibles[k][0],
                      rr_tp=round(float(rr[k]), 2), **kw), "ok"

    if pe["mode"] == "ouverture":
        return valider(ltf.o[i_debut], crt.ts_extreme + (marge if s < 0 else -marge), i_debut,
                       a_la_cloture=False)

    # modes choch et zone : structure ltf depuis un peu avant la TS
    retro = pe["retro_ltf"] or max(12, ratio // 2)
    i0 = max(0, int(np.searchsorted(e, crt.epoch_ts)) - retro)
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
        # le prix repasse au-delà de la mèche de la TS : CRT invalidé ; il atteint le bout du range sans nous : raté
        if (ltf.h[t] > crt.ts_extreme) if s < 0 else (ltf.l[t] < crt.ts_extreme):
            return None, "invalide"
        if (ltf.l[t] <= crt.tp2) if s < 0 else (ltf.h[t] >= crt.tp2):
            return None, "rate"
        # CHoCH : clôture sous le dernier creux (vente) / au-dessus du dernier sommet (achat)
        niveau = dern_cre if s < 0 else dern_som
        if niveau is None:
            continue
        if not (ltf.c[t] < ltf.l[niveau] if s < 0 else ltf.c[t] > ltf.h[niveau]):
            continue
        # jambe de la cassure : du dernier sommet (vente) / creux (achat) jusqu'à la bougie de cassure
        ref = dern_som if s < 0 else dern_cre
        k0 = ref if ref is not None and ref <= t else i0
        if s < 0:
            k_ext = k0 + int(np.argmax(ltf.h[k0:t + 1]))
            sl_base, liq = ltf.h[k_ext], float(ltf.l[k_ext:t + 1].min())
        else:
            k_ext = k0 + int(np.argmin(ltf.l[k0:t + 1]))
            sl_base, liq = ltf.l[k_ext], float(ltf.h[k_ext:t + 1].max())
        # confirmation ltf (étapes 3 et 4 de son plan) : l'extrême de la jambe a pris de la liquidité (dépassé un
        # ancien sommet / creux ltf), puis l'impulsion qui casse la structure a laissé une imbalance (FVG)
        anciens = [q for q in range(i0, k_ext - n + 1) if (ltf.som[q] if s < 0 else ltf.cre[q])]
        liq_prise = any((ltf.h[k_ext] > ltf.h[q]) if s < 0 else (ltf.l[k_ext] < ltf.l[q]) for q in anciens)
        fvg = any((ltf.l[q - 1] > ltf.h[q + 1]) if s < 0 else (ltf.h[q - 1] < ltf.l[q + 1])
                  for q in range(k_ext + 1, t))
        confirme = bool(liq_prise and fvg)
        if p["regles"].get("confirmation_ltf") and not confirme:
            continue
        # sessions : la cassure doit arriver pendant l'ouverture de Londres ou de New York
        if p["regles"].get("killzone") and not en_killzone(int(e[t]) + GRAN[ltf.unite]):
            continue
        # deux CHoCH d'affilée sur l'unité ltf (dans la dernière bougie htf) : le marché hésite, range -> on ne trade pas
        fen = ltf.tend[max(1, t - ratio + 1):t + 1]
        avant = ltf.tend[max(0, t - ratio):t]
        range_ = int(((fen != avant) & (avant != 0)).sum()) >= 2
        if p["regles"].get("pas_de_range") and range_:
            continue
        sl = (crt.ts_extreme if pe["sl"] == "ts" else sl_base) + (marge if s < 0 else -marge)
        atr_t = float(ltf.atr.iloc[t])

        def poche_contre(prix_e: float) -> bool:
            """Equal highs (vente) / equal lows (achat) pas encore balayés juste derrière l'entrée : le prix ira
            probablement les chercher (donc toucher le SL) avant de partir dans notre sens."""
            piv = ltf.som if s < 0 else ltf.cre
            ks = [q for q in range(max(0, t - 3 * ratio), t - n + 1) if piv[q]]
            niv = []
            for q in ks:
                v = ltf.h[q] if s < 0 else ltf.l[q]
                apres = ltf.h[q + 1:t + 1].max() if s < 0 else ltf.l[q + 1:t + 1].min()
                if (apres < v) if s < 0 else (apres > v):        # pas encore balayé
                    niv.append(v)
            niv.sort()
            poches = [max(a, b) if s < 0 else min(a, b) for a, b in zip(niv, niv[1:]) if abs(a - b) <= 0.1 * atr_t]
            haut, bas = (sl + 0.5 * atr_t, prix_e) if s < 0 else (prix_e, sl - 0.5 * atr_t)
            return any(min(bas, haut) <= v <= max(bas, haut) for v in poches)

        def ok_poche(prix_e: float) -> tuple[bool, bool]:
            contre = poche_contre(prix_e)
            return (not (p["regles"].get("liquidite_contre") and contre)), contre

        if pe["mode"] == "choch":
            ok, contre = ok_poche(ltf.c[t])
            if not ok:
                continue
            return valider(ltf.c[t], sl, t, confirmation_ltf=confirme, poche_contre=contre, range_ltf=range_)
        if pe["mode"] == "ote":
            # OTE (Fibonacci 0,62 - 0,786 de la jambe de cassure) : ordre limite au niveau choisi, SL au-delà du
            # point protégé (l'extrême de la jambe), objectif : la liquidité externe (le bout de la jambe)
            r = pe["ote_niveau"]
            prix = liq + r * (sl_base - liq)
            ok, contre = ok_poche(prix)
            if not ok:
                continue
            zone = tuple(sorted((liq + 0.62 * (sl_base - liq), liq + 0.786 * (sl_base - liq))))
            if (prix - ltf.c[t]) * s >= 0:
                return valider(ltf.c[t], sl, t, zone=zone, confirmation_ltf=confirme, poche_contre=contre,
                               range_ltf=range_)
            return valider(prix, sl, t, liq=liq, limite=True, zone=zone, confirmation_ltf=confirme,
                           poche_contre=contre, range_ltf=range_,
                           expire=int(e[t]) + GRAN[ltf.unite] + pe["validite_zone"] * g)
        if pe["mode"] == "fvg":
            # imbalance de l'impulsion (vidéo SMC) : ordre limite sur le bord le plus proche du dernier FVG pas encore
            # comblé, SL au-delà du point protégé (l'extrême de la jambe)
            gaps = []
            for q in range(k_ext + 1, t):
                if s < 0 and ltf.l[q - 1] > ltf.h[q + 1]:
                    bas_g, haut_g = ltf.h[q + 1], ltf.l[q - 1]
                    if ltf.h[q + 2:t + 1].max(initial=-np.inf) < bas_g:
                        gaps.append((float(bas_g), float(haut_g)))
                elif s > 0 and ltf.h[q - 1] < ltf.l[q + 1]:
                    bas_g, haut_g = ltf.h[q - 1], ltf.l[q + 1]
                    if ltf.l[q + 2:t + 1].min(initial=np.inf) > haut_g:
                        gaps.append((float(bas_g), float(haut_g)))
            if not gaps:
                continue
            zone = gaps[-1]
            prix = zone[0] if s < 0 else zone[1]
            ok, contre = ok_poche(prix)
            if not ok:
                continue
            return valider(prix, sl, t, liq=liq, limite=True, zone=zone, confirmation_ltf=confirme,
                           poche_contre=contre, range_ltf=range_,
                           expire=int(e[t]) + GRAN[ltf.unite] + pe["validite_zone"] * g)
        # zone : la dernière bougie de sens contraire au trade autour de l'extrême de la jambe (order block / MMZ)
        zc = k_ext
        for k in range(k_ext, max(k0, k_ext - 3) - 1, -1):
            if (ltf.c[k] > ltf.o[k]) if s < 0 else (ltf.c[k] < ltf.o[k]):
                zc = k
                break
        zone = (float(ltf.l[zc]), float(sl_base)) if s < 0 else (float(sl_base), float(ltf.h[zc]))
        proximal = zone[0] if s < 0 else zone[1]
        prix = proximal if pe["zone_entree"] == "proximal" else (zone[0] + zone[1]) / 2
        ok, contre = ok_poche(prix)
        if not ok:
            continue
        if (prix - ltf.c[t]) * s >= 0:                       # la zone n'est pas meilleure que le prix actuel : au marché
            return valider(ltf.c[t], sl, t, liq=None, zone=zone, confirmation_ltf=confirme, poche_contre=contre,
                           range_ltf=range_)
        return valider(prix, sl, t, liq=liq, limite=True, zone=zone, confirmation_ltf=confirme,
                       poche_contre=contre, range_ltf=range_,
                       expire=int(e[t]) + GRAN[ltf.unite] + pe["validite_zone"] * g)
    return (None, "pas_de_choch") if i_fin <= len(e) - 1 else (None, "attente")


# ------------------------------------------------------------------ simulation d'un trade (backtest)
GESTIONS = ("tp", "tp1", "crm", "tp2", "tp3", "fin_range", "echelle")


def simuler(crt: Crt, ent: Entree, ltf: ContexteLtf, p: dict, spread: float = 0.0) -> dict:
    """Résultat en R (1 R = distance entrée -> SL, spread compris) pour plusieurs gestions :
      tp              : tout fermé au TP unique du signal (config gestion.tp) ;
      tp1 / tp2 / tp3 : tout fermé à la 1re / 2e / 3e cible (la dernière s'il y en a moins) ;
      crm             : tout fermé au CRM (milieu du range) ;
      fin_range       : tout fermé au bout du range (CRL / CRH, le TP2 du PDF) ;
      echelle         : une part par cible (3 au plus), SL au prix d'entrée dès la première atteinte.
    Ordre limite : déclenché si le prix revient sur la zone avant l'expiration et avant d'avoir atteint la 1re cible.
    Si le SL et une cible sont touchés dans la même bougie, on compte le SL (prudent)."""
    s = crt.sens
    e = ltf.epochs
    contre = (lambda t, x: ltf.h[t] >= x) if s < 0 else (lambda t, x: ltf.l[t] <= x)   # prix contre nous
    pour = (lambda t, x: ltf.l[t] <= x) if s < 0 else (lambda t, x: ltf.h[t] >= x)     # prix pour nous
    debut = ent.i + 1 if ent.a_la_cloture else ent.i
    if ent.limite:
        f = None
        # l'ordre est annulé si le prix atteint le milieu du range (CRM) sans revenir sur la zone, ou à l'expiration
        annul = next((v for n, v in ent.cibles if not n.startswith("liquidité")), ent.tp1)
        for t in range(ent.i + 1, len(e)):
            if e[t] >= ent.expire or pour(t, annul):
                break
            if contre(t, ent.prix):
                f = t
                break
        if f is None:
            fini = len(e) and (e[-1] >= ent.expire or pour(len(e) - 1, annul))
            return {"declenche": False} if fini else {"declenche": None}
        if contre(f, ent.sl):                                   # zone et SL dans la même bougie
            return {"declenche": True, **{g: -1.0 for g in GESTIONS}, **{f"{g}_sortie": "sl" for g in GESTIONS}}
        debut = f + 1
    risque = (ent.prix - ent.sl) * s + spread
    fin_epoch = int(e[debut - 1]) + p["gestion"]["duree_max"] * GRAN[crt.unite]
    i_fin = min(len(e) - 1, int(np.searchsorted(e, fin_epoch)))
    gain = lambda prix: ((prix - ent.prix) * s - spread) / risque   # noqa: E731
    niv = [v for _, v in ent.cibles]
    fin_nom = "CRL" if s < 0 else "CRH"
    i_range = next((k for k, (nom, _) in enumerate(ent.cibles) if nom == fin_nom), len(niv) - 1)
    plans = {"tp": [(ent.tp if ent.tp is not None else niv[0], 1.0)]}
    plans.update({f"tp{k}": [(niv[min(k, len(niv)) - 1], 1.0)] for k in (1, 2, 3)})
    plans["crm"] = [(next((v for nom, v in ent.cibles if nom == "CRM"), niv[0]), 1.0)]
    plans["fin_range"] = [(niv[i_range], 1.0)]
    m = min(3, len(niv))
    plans["echelle"] = [(niv[k], 1.0 / m) for k in range(m)]

    res = {"declenche": True}
    for gest, sorties in plans.items():
        reste, total, sl, k, sortie = 1.0, 0.0, ent.sl, 0, None
        for t in range(debut, i_fin + 1):
            if contre(t, sl):
                total += reste * gain(sl)
                reste, sortie = 0.0, "sl" if k == 0 else "be"
                break
            while k < len(sorties) and pour(t, sorties[k][0]):
                total += sorties[k][1] * gain(sorties[k][0])
                reste -= sorties[k][1]
                k += 1
                if gest == "echelle":
                    sl = ent.prix                                # SL au prix d'entrée après la 1re cible
            if k == len(sorties):
                reste, sortie = 0.0, f"cible{k}"
                break
        if reste > 1e-9:
            if i_fin >= len(e) - 1 and e[-1] < fin_epoch:
                res[gest] = None                                # pas encore fini (fin des données)
                continue
            total += reste * gain(ltf.c[i_fin])
            sortie = sortie or "temps"
        res[gest] = round(float(total), 4)
        res[f"{gest}_sortie"] = sortie
    return res
