"""Bougies Deriv (API publique, aucun compte) : récupération paginée, cache CSV, regroupement.

Les bougies sont des DataFrame avec les colonnes : epoch (ouverture, secondes UTC), open, high, low, close.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

import pandas as pd

WS_URL = "wss://api.derivws.com/trading/v1/options/ws/public"
GRAN = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}
SEMAINE = 7 * 86400                         # W1 : construit à partir du D1 (Deriv ne fournit pas de bougies hebdo)
GRAN_TOUTES = {**GRAN, "W1": SEMAINE}
MAX_PAR_REQUETE = 5000                      # limite Deriv par requête
log = logging.getLogger("crt.data")


def _frame(raw: list) -> pd.DataFrame:
    df = pd.DataFrame(raw, columns=["epoch", "open", "high", "low", "close"])
    if df.empty:
        return df
    df["epoch"] = df["epoch"].astype("int64")
    df[["open", "high", "low", "close"]] = df[["open", "high", "low", "close"]].astype(float)
    return df.drop_duplicates("epoch").sort_values("epoch").reset_index(drop=True)


async def _requete(ws, req: dict, n: int) -> dict:
    req = dict(req, req_id=n)
    await ws.send(json.dumps(req))
    while True:
        resp = json.loads(await asyncio.wait_for(ws.recv(), 60))
        if resp.get("req_id") == n:
            return resp


async def _historique(code: str, g: int, depuis: int, nb: int | None) -> list:
    import websockets                                   # importé ici : inutile pour le backtest hors ligne

    out: list = []
    fin: int | str = "latest"
    async with websockets.connect(WS_URL, open_timeout=30, close_timeout=5, max_size=2 ** 24) as ws:
        for n in range(1, 400):
            count = MAX_PAR_REQUETE if nb is None else min(MAX_PAR_REQUETE, nb - len(out))
            if count <= 0:
                break
            resp = await _requete(ws, {"ticks_history": code, "adjust_start_time": 1, "count": count, "end": fin,
                                       "granularity": g, "style": "candles"}, n)
            if "error" in resp:
                raise RuntimeError(f"{code} ({g}s) : {resp['error'].get('message')}")
            bloc = resp.get("candles", [])
            if not bloc:
                break
            premier = int(bloc[0]["epoch"])
            if out and premier >= int(out[0]["epoch"]):      # plus rien de plus ancien : début de l'historique
                break
            out = [b for b in bloc if not out or b["epoch"] < out[0]["epoch"]] + out
            if premier <= depuis:
                break
            fin = premier - 1
    return out


def telecharger(code: str, unite: str, depuis: int = 0, nb: int | None = None) -> pd.DataFrame:
    """Bougies de `code` en `unite` depuis l'epoch `depuis` (ou les `nb` dernières). Inclut la bougie en cours."""
    df = _frame(asyncio.run(_historique(code, GRAN[unite], depuis, nb)))
    return df[df["epoch"] >= depuis].reset_index(drop=True) if depuis else df


async def _plusieurs(demandes: list[tuple[str, str, int]]) -> dict:
    import websockets

    out = {}
    async with websockets.connect(WS_URL, open_timeout=30, close_timeout=5, max_size=2 ** 24) as ws:
        for n, (code, unite, nb) in enumerate(demandes, start=1):
            resp = await _requete(ws, {"ticks_history": code, "adjust_start_time": 1, "count": nb, "end": "latest",
                                       "granularity": GRAN[unite], "style": "candles"}, n)
            if "error" in resp:
                log.warning("%s %s : %s", code, unite, resp["error"].get("message"))
                continue
            out[(code, unite)] = _frame(resp.get("candles", []))
    return out


def recentes(demandes: list[tuple[str, str, int]]) -> dict:
    """Les `nb` dernières bougies pour chaque (code, unité, nb), sur une seule connexion (usage du bot en direct)."""
    return asyncio.run(_plusieurs(demandes))


def terminees(df: pd.DataFrame, unite: str, maintenant: float | None = None) -> pd.DataFrame:
    """Garde seulement les bougies terminées (Deriv renvoie aussi la bougie en cours)."""
    maintenant = time.time() if maintenant is None else maintenant
    return df[df["epoch"] + GRAN[unite] <= maintenant].reset_index(drop=True)


def regrouper(df: pd.DataFrame, unite: str) -> pd.DataFrame:
    """Construit des bougies plus grandes (ex. H4 -> D1, D1 -> W1) à partir de bougies plus petites (minuit UTC, lundi)."""
    g = GRAN_TOUTES[unite]
    decalage = 4 * 86400 if unite == "W1" else 0           # semaines du lundi (l'epoch 0 est un jeudi)
    cle = ((df["epoch"] - decalage) // g) * g + decalage
    out = df.groupby(cle).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
    return out.rename_axis("epoch").reset_index()


# ------------------------------------------------------------------ cache CSV (backtest)
def chemin_cache(dossier: Path, code: str, unite: str) -> Path:
    return Path(dossier) / f"{code}_{unite}.csv"


def lire_cache(dossier: Path, code: str, unite: str) -> pd.DataFrame:
    p = chemin_cache(dossier, code, unite)
    if not p.exists():
        raise FileNotFoundError(f"{p} absent : lance d'abord `python -m crt.telecharger` (ou le workflow « donnees »).")
    return _frame(pd.read_csv(p).to_dict("records"))


def ecrire_cache(dossier: Path, code: str, unite: str, df: pd.DataFrame) -> Path:
    p = chemin_cache(dossier, code, unite)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(p, index=False)
    return p
