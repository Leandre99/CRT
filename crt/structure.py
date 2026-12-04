"""Structure de marché (livre « How to become a Money Maker », modules 1 et 4) :
pivots (sommets / creux), tendance par BOS, dealing range premium / discount, ATR.

Convention : un pivot à l'indice i n'est CONNU qu'à l'indice i + n (il faut n bougies après lui).
Toutes les fonctions qui reçoivent un indice « jusqu'à » n'utilisent que ce qui était connu à ce moment-là
(pas de regard vers le futur dans le backtest).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """ATR de Wilder : taille moyenne des bougies, écarts compris."""
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def pivots(df: pd.DataFrame, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Booléens (sommet, creux) : high strictement plus haut que les n bougies de chaque côté (idem pour les creux,
    une égalité à gauche est tolérée pour ne pas rater les doubles sommets)."""
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    m = len(df)
    som = np.zeros(m, bool)
    cre = np.zeros(m, bool)
    for i in range(n, m - n):
        gh, dh = h[i - n:i], h[i + 1:i + n + 1]
        gl, dl = l[i - n:i], l[i + 1:i + n + 1]
        som[i] = h[i] >= gh.max() and h[i] > dh.max()
        cre[i] = l[i] <= gl.min() and l[i] < dl.min()
    return som, cre


def pivots_connus(som: np.ndarray, cre: np.ndarray, n: int, jusqua: int) -> tuple[list[int], list[int]]:
    """Indices des sommets et creux déjà confirmés à l'indice `jusqua` (inclus)."""
    lim = jusqua - n
    return [i for i in np.flatnonzero(som) if i <= lim], [i for i in np.flatnonzero(cre) if i <= lim]


def tendance(df: pd.DataFrame, n: int) -> np.ndarray:
    """Tendance à chaque bougie, connue à sa clôture : +1 haussière, -1 baissière, 0 inconnue.
    Une clôture au-dessus du dernier sommet confirmé = BOS haussier (tendance +1) ; sous le dernier creux = -1."""
    som, cre = pivots(df, n)
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    out = np.zeros(len(df), int)
    t, dern_som, dern_cre = 0, None, None
    for i in range(len(df)):
        j = i - n                                   # pivot qui devient connu à cette bougie
        if j >= 0:
            if som[j]:
                dern_som = h[j]
            if cre[j]:
                dern_cre = l[j]
        if dern_som is not None and c[i] > dern_som:
            t, dern_som = 1, None                   # sommet cassé : il ne compte plus
        elif dern_cre is not None and c[i] < dern_cre:
            t, dern_cre = -1, None
        out[i] = t
    return out


def dealing_range(df: pd.DataFrame, som: np.ndarray, cre: np.ndarray, n: int, jusqua: int) -> tuple[float, float] | None:
    """Dernier sommet et dernier creux confirmés avant `jusqua` : (bas, haut) du range pour premium / discount."""
    s, c = pivots_connus(som, cre, n, jusqua)
    if not s or not c:
        return None
    haut, bas = float(df["high"].iloc[s[-1]]), float(df["low"].iloc[c[-1]])
    return (bas, haut) if haut > bas else None


def position_range(prix: float, rng: tuple[float, float]) -> float:
    """0 = bas du range, 1 = haut. Au-dessus de 0,5 : premium (on vend) ; en dessous : discount (on achète)."""
    bas, haut = rng
    return (prix - bas) / (haut - bas)
