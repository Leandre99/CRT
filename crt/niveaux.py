"""Niveaux clés d'une unité de temps, tels que les décrivent ses documents :

- Money Maker Zones (livre, modules 2, 3 et 7) : 2 ou 3 bougies au sommet (S) ou au creux (B) d'un mouvement,
  la bougie qui manipule (la dernière bougie de sens contraire) et celle qui prend la liquidité. Une BONNE zone
  a cassé la structure (BOS / CHoCH) et laissé une imbalance (FVG). Premium / discount : vérifié au moment du trade.
- Liquidité (livre, module 4) : un ancien sommet ou creux pas encore balayé.
- MSNR (ses graphiques) : niveaux Classic A / V (sommets et creux du graphique en ligne, sur les clôtures) et
  QM (Quasimodo : haut, bas, plus haut plus haut, cassure du bas -> niveau du premier haut).

Chaque niveau porte l'indice de la bougie à partir de laquelle il est CONNU (pas de regard vers le futur).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import structure as st


@dataclass
class Niveau:
    type: str            # "mmz", "liquidite", "classic", "qm"
    sens: int            # -1 : niveau de vente (résistance, au-dessus du prix), +1 : niveau d'achat (support)
    bas: float           # pour un niveau simple, bas == haut
    haut: float
    i_connu: int         # indice de la bougie à la clôture de laquelle le niveau est connu
    epoch_connu: int     # epoch de clôture de cette bougie
    detail: str = ""


def _fvg_baissier(h: np.ndarray, l: np.ndarray, i: int) -> bool:
    """Imbalance baissière centrée sur la bougie i : le bas de i-1 reste au-dessus du haut de i+1."""
    return l[i - 1] > h[i + 1]


def _fvg_haussier(h: np.ndarray, l: np.ndarray, i: int) -> bool:
    return h[i - 1] < l[i + 1]


def zones_mmz(df: pd.DataFrame, n: int, g: int, max_bos: int = 30) -> list[Niveau]:
    """Money Maker Zones valides : la zone a provoqué une cassure de structure ET laissé une imbalance."""
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    ep = df["epoch"].to_numpy()
    som, cre = st.pivots(df, n)
    m = len(df)
    out = []
    for sens, pivots_ext, pivots_opp in ((-1, som, cre), (1, cre, som)):
        idx_opp = np.flatnonzero(pivots_opp)
        for k in np.flatnonzero(pivots_ext):
            # bougie qui manipule : la dernière bougie de sens contraire au mouvement qui suit (k, k-1 ou k-2)
            ob = k
            for j in range(k, max(-1, k - 3), -1):
                if (c[j] > o[j]) if sens < 0 else (c[j] < o[j]):
                    ob = j
                    break
            bas, haut = (l[ob], h[k]) if sens < 0 else (l[k], h[ob])
            # structure cassée : clôture au-delà du dernier creux (S) / sommet (B) connu avant le pivot
            avant = idx_opp[idx_opp + n <= k]
            if not len(avant):
                continue
            niveau_bos = l[avant[-1]] if sens < 0 else h[avant[-1]]
            b = None
            for t in range(k + 1, min(m, k + 1 + max_bos)):
                if (h[t] > h[k]) if sens < 0 else (l[t] < l[k]):     # la zone est dépassée avant la cassure : invalide
                    break
                if (c[t] < niveau_bos) if sens < 0 else (c[t] > niveau_bos):
                    b = t
                    break
            if b is None:
                continue
            # imbalance laissée par l'impulsion, entre la zone et la cassure
            fvg = [i for i in range(k + 1, min(b + 1, m - 1))
                   if (_fvg_baissier(h, l, i) if sens < 0 else _fvg_haussier(h, l, i))]
            if not fvg:
                continue
            i_connu = max(b, fvg[0] + 1, k + n)
            if i_connu >= m:
                continue
            out.append(Niveau("mmz", sens, float(bas), float(haut), int(i_connu), int(ep[i_connu]) + g,
                              "zone (OB + liquidité) qui a cassé la structure avec imbalance"))
    return out


def liquidites(df: pd.DataFrame, n: int, g: int) -> list[Niveau]:
    """Anciens sommets (liquidité au-dessus, niveau de vente) et creux (au-dessous, niveau d'achat)."""
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    ep = df["epoch"].to_numpy()
    som, cre = st.pivots(df, n)
    out = []
    for k in np.flatnonzero(som):
        if k + n < len(df):
            out.append(Niveau("liquidite", -1, float(h[k]), float(h[k]), int(k + n), int(ep[k + n]) + g, "ancien sommet"))
    for k in np.flatnonzero(cre):
        if k + n < len(df):
            out.append(Niveau("liquidite", 1, float(l[k]), float(l[k]), int(k + n), int(ep[k + n]) + g, "ancien creux"))
    return out


def msnr(df: pd.DataFrame, n: int, g: int) -> list[Niveau]:
    """Niveaux MSNR : Classic A / V (pivots du graphique en ligne, niveau au corps) et QM."""
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    ep = df["epoch"].to_numpy()
    m = len(df)
    out = []
    # Classic A / V : pivots sur les clôtures
    for k in range(n, m - n):
        gauche, droite = c[k - n:k], c[k + 1:k + n + 1]
        if c[k] >= gauche.max() and c[k] > droite.max():
            out.append(Niveau("classic", -1, float(max(o[k], c[k])), float(max(o[k], c[k])), k + n,
                              int(ep[k + n]) + g, "Classic A"))
        if c[k] <= gauche.min() and c[k] < droite.min():
            out.append(Niveau("classic", 1, float(min(o[k], c[k])), float(min(o[k], c[k])), k + n,
                              int(ep[k + n]) + g, "Classic V"))
    # QM : suite de pivots (haut, bas, plus haut plus haut) puis clôture sous le bas -> niveau du premier haut
    som, cre = st.pivots(df, n)
    piv = sorted([(k, 1) for k in np.flatnonzero(som)] + [(k, -1) for k in np.flatnonzero(cre)])
    for a in range(len(piv) - 2):
        (k1, t1), (k2, t2), (k3, t3) = piv[a], piv[a + 1], piv[a + 2]
        if (t1, t2, t3) == (1, -1, 1) and h[k3] > h[k1]:              # QM de vente
            for t in range(k3 + 1, min(m, k3 + 40)):
                if h[t] > h[k3]:
                    break
                if c[t] < l[k2]:
                    i = max(t, k3 + n)
                    if i < m:
                        out.append(Niveau("qm", -1, float(h[k1]), float(h[k1]), i, int(ep[i]) + g, "QM"))
                    break
        if (t1, t2, t3) == (-1, 1, -1) and l[k3] < l[k1]:             # QM d'achat
            for t in range(k3 + 1, min(m, k3 + 40)):
                if l[t] < l[k3]:
                    break
                if c[t] > h[k2]:
                    i = max(t, k3 + n)
                    if i < m:
                        out.append(Niveau("qm", 1, float(l[k1]), float(l[k1]), i, int(ep[i]) + g, "QM"))
                    break
    return out


def tous(df: pd.DataFrame, n: int, g: int, types: tuple = ("mmz", "liquidite", "msnr")) -> list[Niveau]:
    out = []
    if "mmz" in types:
        out += zones_mmz(df, n, g)
    if "liquidite" in types:
        out += liquidites(df, n, g)
    if "msnr" in types:
        out += msnr(df, n, g)
    return out


def touches(niveaux: list[Niveau], sens: int, ts_extreme: float, ts_close: float, epoch_ts: int,
            ref: pd.DataFrame, retro_epochs: int) -> list[Niveau]:
    """Niveaux de ce sens touchés par la TS et frais jusque-là.
    Vente : la mèche de la TS monte dans le niveau (ou au-dessus) et la TS clôture en dessous de son haut.
    Frais : connu avant la TS, et aucune bougie de `ref` (unité du CRT) ne l'a touché entre le moment où il est connu
    et la TS. Les niveaux plus vieux que `retro_epochs` secondes sont ignorés."""
    e = ref["epoch"].to_numpy()
    h, l = ref["high"].to_numpy(), ref["low"].to_numpy()
    out = []
    for nv in niveaux:
        if nv.sens != sens or nv.epoch_connu > epoch_ts or nv.epoch_connu < epoch_ts - retro_epochs:
            continue
        if sens < 0:
            if not (ts_extreme >= nv.bas and ts_close <= nv.haut):
                continue
        else:
            if not (ts_extreme <= nv.haut and ts_close >= nv.bas):
                continue
        a, b = np.searchsorted(e, nv.epoch_connu), np.searchsorted(e, epoch_ts)
        if b > a and ((h[a:b].max() >= nv.bas) if sens < 0 else (l[a:b].min() <= nv.haut)):
            continue                                            # déjà touché avant : plus frais
        out.append(nv)
    return out
