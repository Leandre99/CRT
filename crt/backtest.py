"""Backtest de la stratégie CRT sur l'historique téléchargé (dossier data/).

    python -m crt.backtest                         # réglages de config.json, résumé à l'écran
    python -m crt.backtest --variantes             # compare les variantes (règle, entrée, SL, filtres)
    python -m crt.backtest --graphiques 10         # dessine les 10 derniers trades dans graphiques/

Hypothèses (prudentes) : un trade par CRT ; si le SL et un TP sont touchés dans la même bougie, c'est le SL qui
compte ; spread du config déduit à chaque trade ; aucune règle ne regarde le futur (pivots confirmés seulement).
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .config import charger, _fusion
from .data import GRAN, lire_cache, regrouper
from .strategie import GESTIONS, REGLES_HTF, note, SUPERIEURE, spread_pour, ContexteHtf, ContexteLtf, chercher_entree, confluences, detecter_crt, en_killzone, simuler

FILTRES = ("niveau_cle", "biais", "premium_discount", "tendance", "liquidite", "session")


def aligner(df: pd.DataFrame, unite: str) -> pd.DataFrame:
    """Retire les bougies mal alignées (la première renvoyée par Deriv l'est parfois)."""
    return df[df["epoch"] % GRAN[unite] == 0].reset_index(drop=True)


def trades(code: str, htf_u: str, ltf_u: str, p: dict, dossier: str = "data",
           donnees: dict | None = None) -> pd.DataFrame:
    """Un enregistrement par CRT détecté : confluences, entrée (ou raison du refus) et résultats en R."""
    if donnees is None:
        donnees = {}
    for u in (htf_u, ltf_u):
        if u not in donnees:
            donnees[u] = aligner(lire_cache(Path(dossier), code, u), u)
    htf, ltf = donnees[htf_u], donnees[ltf_u]
    sup_u = SUPERIEURE.get(htf_u)
    if sup_u and sup_u not in donnees:
        try:
            donnees[sup_u] = (regrouper(donnees.get("D1", htf), "W1") if sup_u == "W1"
                              else aligner(lire_cache(Path(dossier), code, sup_u), sup_u))
        except FileNotFoundError:
            donnees[sup_u] = None
    ch, cl = ContexteHtf(htf, p, htf_u, donnees.get(sup_u)), ContexteLtf(ltf, p, ltf_u)
    spread = spread_pour(code, p, cl)
    lignes = []
    for i in range(1, len(htf)):
        crt = detecter_crt(htf, i, p, ch.atr, htf_u)
        if crt is None:
            continue
        conf = confluences(crt, ch)
        ent, raison = chercher_entree(crt, cl, p, spread)
        ligne = {"date_ts": pd.to_datetime(crt.epoch_ts, unit="s"), "sens": crt.nom_sens, "crh": crt.crh,
                 "crl": crt.crl, "ts": crt.ts_extreme, "raison": raison, "i_ts": i,
                 **{k: conf[k] for k in FILTRES if k in conf}, "niveaux": " ; ".join(conf["_niveaux"])}
        if ent is not None:
            ligne.update(date_entree=pd.to_datetime(ent.epoch, unit="s"), entree=ent.prix, sl=ent.sl,
                         tp=ent.tp, tp_nom=ent.tp_nom, rr_tp=ent.rr_tp, limite=ent.limite,
                         confirmation_ltf=ent.confirmation_ltf, range_ltf=ent.range_ltf,
                         poche_contre=ent.poche_contre, note=note(conf, ent)[1], session=en_killzone(ent.epoch),
                         cibles=" / ".join(f"{n} {v:.2f}" for n, v in ent.cibles), rr=str(ent.rr))
            ligne.update(simuler(crt, ent, cl, p, spread))
        else:
            ligne["session"] = False
        lignes.append(ligne)
    return pd.DataFrame(lignes)


def ensemble(liste: list) -> pd.Series:
    """Résultats de plusieurs déclencheurs sur les mêmes CRT : un seul trade par CRT, celui qui entre le premier."""
    lignes = []
    for s, ps, df in liste:
        if df.empty or "declenche" not in df:
            continue
        g = ps["gestion"]["sortie"]
        d = df[df["declenche"] == True]  # noqa: E712
        for f in tuple(k for k in REGLES_HTF if ps["regles"].get(k)) + tuple(ps["filtres"]["obligatoires"]):
            d = d[d[f]]
        lignes.append(d[["date_ts", "date_entree", g]].rename(columns={g: "R"}))
    if not lignes:
        return pd.Series(dtype=float)
    t = pd.concat(lignes).sort_values("date_entree").drop_duplicates("date_ts")
    return t.set_index("date_ts")["R"].sort_index()


def stats(r: pd.Series) -> dict:
    """Statistiques d'une série de résultats en R (trades terminés seulement)."""
    r = r.dropna().astype(float)
    if r.empty:
        return {"trades": 0}
    cum = r.cumsum()
    dd = float((cum - cum.cummax().clip(lower=0)).min())
    gains, pertes = r[r > 0].sum(), -r[r < 0].sum()
    return {"trades": int(len(r)), "gagnants_%": round(100 * float((r > 0).mean()), 1),
            "R_moyen": round(float(r.mean()), 3), "R_total": round(float(r.sum()), 2),
            "profit_factor": round(float(gains / pertes), 2) if pertes > 0 else None,
            "drawdown_R": round(dd, 2)}


def resume(df: pd.DataFrame, filtres: tuple = ()) -> dict:
    """Stats par gestion, avec les filtres demandés, plus la stabilité (1re moitié / 2e moitié de la période)."""
    if df.empty or "entree" not in df:
        return {"crt": int(len(df)), "entrees": 0}
    d = df[df["entree"].notna()]
    if "declenche" in d:
        d = d[d["declenche"] == True]  # noqa: E712  (ordres limites jamais déclenchés : pas de trade)
    for f in filtres:
        d = d[d[f]]
    out = {"crt": int(len(df) if not filtres else df[np.logical_and.reduce([df[f] for f in filtres])].shape[0]),
           "entrees": int(len(d))}
    for g in GESTIONS:
        out[g] = stats(d[g]) if g in d else {"trades": 0}
        if g in d and len(d):
            m = d["date_ts"].iloc[0] + (d["date_ts"].iloc[-1] - d["date_ts"].iloc[0]) / 2
            out[g]["R_moyen_1re_moitie"] = stats(d[d["date_ts"] < m][g]).get("R_moyen")
            out[g]["R_moyen_2e_moitie"] = stats(d[d["date_ts"] >= m][g]).get("R_moyen")
    return out


# ------------------------------------------------------------------ comparaison de variantes
VARIANTES_BASE = {
    "regle": ["cloture", "corps"],
    "internes": [0],
    "entree": [("ouverture", "ts", ""), ("choch", "ltf", ""), ("zone", "ltf", "proximal"), ("zone", "ltf", "milieu")],
}
COMBOS_FILTRES = [(), ("tendance",), ("session",), ("tendance", "session"), ("premium_discount",), ("liquidite",)]


def variantes(code: str, setups: list[dict], base: dict, dossier: str = "data") -> pd.DataFrame:
    lignes = []
    cache: dict = {}
    for s in setups:
        donnees = cache.setdefault("d", {})
        for regle, internes, (mode, sl, ze) in itertools.product(*VARIANTES_BASE.values()):
            p = _fusion(base, {"crt": {"regle": regle, "bougies_internes_max": internes},
                               "entree": {"mode": mode, "sl": sl, "zone_entree": ze or "proximal"}})
            df = trades(code, s["htf"], s["ltf"], p, dossier, donnees)
            for filtres in COMBOS_FILTRES:
                r = resume(df, filtres)
                for g in GESTIONS:
                    st = r.get(g, {})
                    lignes.append({"setup": f"{s['htf']}->{s['ltf']}", "regle": regle, "internes": internes,
                                   "entree": mode + (f"-{ze}" if ze else ""), "sl": sl, "filtres": "+".join(filtres) or "aucun", "gestion": g,
                                   "crt": r["crt"], **st})
    return pd.DataFrame(lignes)


REGLES_LTF = ("confirmation_ltf", "killzone", "pas_de_range", "liquidite_contre")


def comparer_regles(code: str, setups: list[dict], base: dict, dossier: str = "data") -> pd.DataFrame:
    """Effet de chaque règle de sa méthode : toutes les combinaisons des 5 règles, pour chaque setup et chaque TP."""
    lignes = []
    for s in setups:
        donnees: dict = {}
        for tp in ("premier", "crm"):
            for ltf_on in itertools.product((False, True), repeat=len(REGLES_LTF)):
                regles = {**{k: False for k in REGLES_HTF}, **dict(zip(REGLES_LTF, ltf_on))}
                p = _fusion(base, {"regles": regles, "gestion": {"tp": tp}})
                try:
                    df = trades(code, s["htf"], s["ltf"], p, dossier, donnees)
                except FileNotFoundError:
                    break
                for htf_on in itertools.product((False, True), repeat=len(REGLES_HTF)):
                    filtres = tuple(k for k, on in zip(REGLES_HTF, htf_on) if on)
                    r = resume(df, filtres)
                    st = r.get("tp", {})
                    actives = list(filtres) + [k for k, on in zip(REGLES_LTF, ltf_on) if on]
                    lignes.append({"setup": f"{s['htf']}->{s['ltf']}", "tp": tp, "nb_regles": len(actives),
                                   "regles": "+".join(actives) or "aucune", **st})
    return pd.DataFrame(lignes)


def tableau(df: pd.DataFrame) -> str:
    """Tableau markdown sans dépendance (tabulate n'est pas requis)."""
    cols = list(df.columns)
    lignes = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lignes.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in r.values) + " |")
    return "\n".join(lignes)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dossier", default="data")
    ap.add_argument("--variantes", action="store_true", help="compare toutes les variantes")
    ap.add_argument("--sortie", default="resultats", help="dossier des CSV et du rapport")
    ap.add_argument("--graphiques", type=int, default=0, help="dessine les N derniers trades")
    ap.add_argument("--regles", action="store_true", help="compare toutes les combinaisons des règles de sa méthode")
    a = ap.parse_args()
    p = charger()
    out = Path(a.sortie)
    out.mkdir(exist_ok=True)
    for nom, code in p["marches"].items():
        par_couple: dict = {}
        for s in p["setups"]:
            ps = _fusion(p, s.get("reglages", {}))
            try:
                df = trades(code, s["htf"], s["ltf"], ps, a.dossier)
            except FileNotFoundError as e:
                print(f"\n=== {nom} : données absentes ({e}) ===")
                continue
            par_couple.setdefault((s["htf"], s["ltf"]), []).append((s, ps, df))
            suffixe = f"_{s['nom']}" if s.get("nom") else ""
            df.to_csv(out / f"trades_{code}_{s['htf']}_{s['ltf']}{suffixe}.csv", index=False)
            print(f"\n=== {nom} : CRT {s['htf']} -> entrée {s['ltf']}{' (' + s['nom'] + ')' if s.get('nom') else ''} ===")
            if not df.empty:
                print("CRT détectés :", len(df), "| raisons :", df["raison"].value_counts().to_dict())
            regles = tuple(k for k in REGLES_HTF if ps["regles"].get(k)) + tuple(ps["filtres"]["obligatoires"])
            print(json.dumps(resume(df, regles), indent=1, ensure_ascii=False, default=str))
            if a.graphiques and not df.empty and nom in (p.get("signaux_marches") or [nom]):
                from .graphique import dessiner_trades
                dessiner_trades(df, code, s["htf"], s["ltf"], ps, a.dossier, a.graphiques)
        for (hu, lu), liste in par_couple.items():
            if len(liste) < 2:
                continue
            print(json.dumps({f"ensemble CRT {hu} -> {lu} (un trade par CRT)": stats(ensemble(liste))},
                             ensure_ascii=False))
        if a.regles:
            r = comparer_regles(code, p["setups"], p, a.dossier)
            if not r.empty:
                r.to_csv(out / f"regles_{code}.csv", index=False)
                print(f"\nComparaison des règles : {out / f'regles_{code}.csv'} ({len(r)} lignes)")
        if a.variantes:
            try:
                v = variantes(code, p["setups"], p, a.dossier)
            except FileNotFoundError:
                continue
            v.to_csv(out / f"variantes_{code}.csv", index=False)
            print(f"\nVariantes enregistrées : {out / f'variantes_{code}.csv'} ({len(v)} lignes)")


if __name__ == "__main__":
    main()
