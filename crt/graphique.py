"""Graphique d'un signal, dans le style des captures TradingView : bougies ltf, range de la bougie de référence
(CRH / CRM / CRL), bougie TS, zone de risque (rouge) et d'objectif (bleu)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from .data import GRAN  # noqa: E402

ROSE, ROSE_FONCE, BLEU, GRIS = "#f2c4cf", "#d9637d", "#bde6f2", "#9e9e9e"


def dessiner(ltf: pd.DataFrame, crt, entree=None, titre: str = "", fichier: str | Path = "signal.png",
             avant: int = 40, apres: int = 30) -> Path:
    """ltf : bougies de l'unité d'entrée ; crt : objet Crt ; entree : objet Entree (ou None pour une alerte setup)."""
    g = GRAN[crt.unite]
    e = ltf["epoch"].to_numpy()
    i_ref = int(np.searchsorted(e, crt.epoch_ref))
    i_ts_fin = int(np.searchsorted(e, crt.epoch_ts + g))
    i_ent = entree.i if entree is not None else i_ts_fin
    a = max(0, i_ref - avant)
    b = min(len(ltf), i_ent + apres)
    d = ltf.iloc[a:b].reset_index(drop=True)
    x_fin = max(len(d), i_ent - a + apres) - 0.5          # espace à droite (signal en direct : la suite n'existe pas)

    fig, ax = plt.subplots(figsize=(12, 6.2), dpi=110)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    # range de la bougie de référence (corps rose, comme sur ses graphiques), prolongé jusqu'à la fin
    x_ref, x_ts = i_ref - a, int(np.searchsorted(e, crt.epoch_ts)) - a
    x_fin_ts = i_ts_fin - a
    ax.add_patch(Rectangle((x_ref - 0.5, crt.crl), x_ts - x_ref, crt.crh - crt.crl, color=ROSE, alpha=0.55, lw=0))
    ax.add_patch(Rectangle((x_ts - 0.5, min(crt.crh, crt.ts_extreme) if crt.sens < 0 else crt.ts_extreme),
                           x_fin_ts - x_ts, abs(crt.ts_extreme - (crt.crh if crt.sens < 0 else crt.crl)),
                           color="#e6e6e6", alpha=0.9, lw=0))
    for niveau, nom, style in ((crt.crh, "CRH", "-"), (crt.crm, "CRM", "--"), (crt.crl, "CRL", "-")):
        ax.plot([x_ref - 0.5, x_fin], [niveau, niveau], color=GRIS, lw=0.8, ls=style)
        ax.text(x_fin + 0.2, niveau, f" {nom} {niveau:.2f}", va="center", fontsize=8, color="#555")
    ax.annotate("TS", (x_ts + (x_fin_ts - x_ts) / 2, crt.ts_extreme), textcoords="offset points",
                xytext=(0, 8 if crt.sens < 0 else -14), ha="center", fontsize=9, color=ROSE_FONCE, weight="bold")

    # bougies
    for i, r in d.iterrows():
        haus = r["close"] >= r["open"]
        coul = "#222" if not haus else "white"
        ax.plot([i, i], [r["low"], r["high"]], color="#222", lw=0.8, zorder=2)
        bas, haut = sorted((r["open"], r["close"]))
        ax.add_patch(Rectangle((i - 0.35, bas), 0.7, max(haut - bas, 1e-9), facecolor=coul, edgecolor="#222",
                               lw=0.8, zorder=3))

    # position : zone d'entrée, risque rouge, objectif bleu jusqu'à la dernière cible, une ligne par TP
    if entree is not None:
        xe = entree.i - a + (1 if entree.a_la_cloture else 0) - 0.5
        larg = x_fin - xe
        cibles = [(entree.tp_nom, entree.tp)] if entree.tp is not None else entree.cibles[:1]   # TP unique
        if entree.zone is not None:
            ax.add_patch(Rectangle((xe - 3, entree.zone[0]), larg + 3, entree.zone[1] - entree.zone[0],
                                   facecolor="none", edgecolor=ROSE_FONCE, lw=1, ls=":"))
        ax.add_patch(Rectangle((xe, min(entree.prix, entree.sl)), larg, abs(entree.sl - entree.prix),
                               color=ROSE_FONCE, alpha=0.25, lw=0))
        ax.add_patch(Rectangle((xe, min(entree.prix, cibles[-1][1])), larg, abs(cibles[-1][1] - entree.prix),
                               color=BLEU, alpha=0.5, lw=0))
        ax.plot([xe, x_fin], [entree.prix, entree.prix], color="#333", lw=1)
        for k, (nom, v) in enumerate(cibles, start=1):
            ax.plot([xe, x_fin], [v, v], color="#2b7a99", lw=0.7, ls=":")
            ax.text(xe + larg * 0.55, v, f"TP {v:.2f}", fontsize=7.5, va="bottom", color="#2b7a99")
        ax.text(xe, entree.sl, f" SL {entree.sl:.2f}", fontsize=8, va="bottom" if crt.sens < 0 else "top")
        ax.text(xe, entree.prix, f" {'Limite' if entree.limite else 'Entrée'} {entree.prix:.2f}", fontsize=8,
                va="bottom" if crt.sens > 0 else "top")

    ticks = np.linspace(0, len(d) - 1, min(8, len(d))).astype(int)
    ax.set_xticks(ticks)
    ax.set_xticklabels([pd.to_datetime(d["epoch"].iloc[t], unit="s").strftime("%d/%m %Hh") for t in ticks], fontsize=8)
    ax.tick_params(axis="y", labelsize=8)
    ax.yaxis.tick_right()
    for s in ("top", "left"):
        ax.spines[s].set_visible(False)
    ax.set_xlim(-1, x_fin + 9)
    ax.set_title(titre, fontsize=11, loc="left")
    fig.tight_layout()
    fichier = Path(fichier)
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(fichier)
    plt.close(fig)
    return fichier


def dessiner_trades(df: pd.DataFrame, code: str, htf_u: str, ltf_u: str, p: dict, dossier: str, n: int,
                    sortie: str = "graphiques") -> None:
    """Dessine les n derniers trades d'un backtest (pour vérifier à l'œil les CRT détectés)."""
    from .backtest import aligner
    from .data import lire_cache
    from .strategie import ContexteHtf, ContexteLtf, chercher_entree, confluences, detecter_crt, spread_pour

    htf = aligner(lire_cache(Path(dossier), code, htf_u), htf_u)
    ltf = aligner(lire_cache(Path(dossier), code, ltf_u), ltf_u)
    ch, cl = ContexteHtf(htf, p, htf_u), ContexteLtf(ltf, p, ltf_u)
    for _, r in df[df["entree"].notna()].tail(n).iterrows():
        crt = detecter_crt(htf, int(r["i_ts"]), p, ch.atr, htf_u)
        confluences(crt, ch)
        ent, _ = chercher_entree(crt, cl, p, spread_pour(code, p, cl))
        g = p["gestion"]["sortie"]
        res = r.get(g, float("nan"))
        etat = "non déclenché" if r.get("declenche") is False else f"{g} : {res:+.2f} R"
        titre = f"{crt.nom_sens} {code} — CRT {htf_u} / entrée {ltf_u} — {r['date_entree']:%d/%m/%Y %Hh} — {etat}"
        dessiner(ltf, crt, ent, titre, Path(sortie) / f"{code}_{htf_u}_{ltf_u}_{r['date_entree']:%Y%m%d_%H}.png")
