"""Bot de SIGNAUX CRT : il ne prend aucune position. Il surveille les marchés et t'envoie sur Telegram :
  1. une alerte quand un CRT se forme sur l'unité htf (la bougie TS vient de clôturer) ;
  2. le signal d'entrée (prix, SL, TP1, TP2, graphique) quand la cassure de structure arrive sur l'unité ltf.
C'est toi qui décides de trader.

    python bot.py --passage      # un passage avec mémoire (GitHub Actions, toutes les 15 min)
    python bot.py --continu      # tourne en continu (serveur), un passage par minute
    python bot.py --once         # un passage sans rien envoyer : affiche ce qu'il voit
    python bot.py --test         # envoie un message d'essai sur Telegram
    python bot.py --telegram     # branche ton bot Telegram (jeton de @BotFather) dans config.json
"""
from __future__ import annotations

import argparse
import json
import logging
import tempfile
import time
import urllib.request
from pathlib import Path

from crt import notifier
from crt.automate import passage_auto
from crt.backtest import aligner
from crt.config import FICHIER, RACINE, _fusion, charger
from crt.data import GRAN, recentes, regrouper, terminees
from crt.strategie import (SUPERIEURE, ContexteHtf, ContexteLtf, chercher_entree, confluences, detecter_crt,
                           filtres_ok, regles_htf_ok, spread_pour)
from crt.strategie import note as _note

ETAT = RACINE / "etat.json"
NB_HTF, NB_LTF = 300, 600
log = logging.getLogger("crt.bot")

NOMS_CONF = {"niveau_cle": "niveau clé", "biais": "biais top-down", "premium_discount": "premium/discount"}


def prix(x: float) -> str:
    return f"{x:.5f}" if x < 10 else f"{x:.3f}" if x < 1000 else f"{x:.2f}"


def ligne_confluences(conf: dict, ent=None) -> str:
    items = [(v, conf.get(k)) for k, v in NOMS_CONF.items()]
    if ent is not None:
        items.insert(2, ("confirmation LTF", ent.confirmation_ltf))
        items += [("pas de range", not ent.range_ltf), ("pas de liquidité contre", not ent.poche_contre)]
    return "Checklist : " + "  ".join(f"{'✅' if ok else '❌'} {v}" for v, ok in items)


def note_signal(conf: dict, ent) -> str:
    return _note(conf, ent)[1]


def message_setup(nom: str, s: dict, crt, conf: dict) -> str:
    cote = "le haut" if crt.sens < 0 else "le bas"
    return (f"🟡 CRT {s['htf']} formé — {nom}\n"
            f"Sens attendu : {crt.nom_sens} ({cote} de la bougie précédente a été balayé)\n"
            f"CRH {prix(crt.crh)} | CRM {prix(crt.crm)} | CRL {prix(crt.crl)}\n"
            f"Mèche TS : {prix(crt.ts_extreme)} (invalidé si le prix repasse au-delà)\n"
            f"J'attends la cassure de structure en {s['ltf']} pour l'entrée.\n"
            f"{ligne_confluences(conf)}")


def message_entree(nom: str, s: dict, crt, ent, conf: dict, sortie: str = "tp") -> str:
    icone = "🔴" if crt.sens < 0 else "🟢"
    if ent.limite:
        fin = time.strftime("%d/%m %Hh%M UTC", time.gmtime(ent.expire))
        ligne = (f"Ordre LIMITE : {prix(ent.prix)} (zone {prix(ent.zone[0])} – {prix(ent.zone[1])}), "
                 f"valable jusqu'au {fin}\n")
    else:
        ligne = f"Entrée : {prix(ent.prix)} (au marché)\n"
    note = note_signal(conf, ent)
    niveaux = f"\nNiveau touché : {', '.join(conf['_niveaux'])}" if conf.get("_niveaux") else ""
    via = f" ({s['nom']})" if s.get("nom") else ""
    return (f"{icone} {crt.nom_sens} {nom} — CRT {s['htf']} / entrée {s['ltf']}{via} — note {note}\n{ligne}"
            f"SL : {prix(ent.sl)}\nTP : {prix(ent.tp)} ({ent.tp_nom}) — R:R {ent.rr_tp:.1f}\n"
            f"{ligne_confluences(conf, ent)}{niveaux}")


def charger_etat() -> dict:
    try:
        return json.loads(ETAT.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def sauver_etat(etat: dict) -> None:
    limite = time.time() - 45 * 86400                          # on oublie ce qui a plus de 45 jours
    etat["envoyes"] = {k: v for k, v in etat.get("envoyes", {}).items() if v >= limite}
    ETAT.write_text(json.dumps(etat, indent=1), encoding="utf-8")


def passage(cfg: dict, etat: dict, envoyer: bool = True, maintenant: float | None = None) -> list[str]:
    """Un passage sur tous les marchés et setups. Renvoie les messages produits."""
    maintenant = time.time() if maintenant is None else maintenant
    premier = "envoyes" not in etat                           # premier passage : on note sans envoyer (pas de vieux signaux)
    envoyes = etat.setdefault("envoyes", {})
    marches = cfg["marches"]
    unites = {u for s in cfg["setups"] for u in (s["htf"], s["ltf"], SUPERIEURE.get(s["htf"], "D1"))} - {"W1"}
    unites |= {"D1"} if any(SUPERIEURE.get(s["htf"]) == "W1" for s in cfg["setups"]) else set()
    htfs = {s["htf"] for s in cfg["setups"]} | {SUPERIEURE.get(s["htf"]) for s in cfg["setups"]}
    demandes = sorted({(code, u, NB_HTF if u in htfs else NB_LTF) for code in marches.values() for u in unites})
    data = recentes(demandes)
    produits = []
    for nom, code in marches.items():
        for s in cfg["setups"]:
            hu, lu = s["htf"], s["ltf"]
            cfg_s = _fusion(cfg, s.get("reglages", {}))          # réglages propres à ce déclencheur
            if (code, hu) not in data or (code, lu) not in data:
                continue
            htf = terminees(aligner(data[(code, hu)], hu), hu, maintenant)
            ltf = terminees(aligner(data[(code, lu)], lu), lu, maintenant)
            if len(htf) < 30 or len(ltf) < 30:
                continue
            su = SUPERIEURE.get(hu)
            if su == "W1":
                sup = regrouper(terminees(aligner(data[(code, "D1")], "D1"), "D1", maintenant), "W1")
            elif su and (code, su) in data:
                sup = terminees(aligner(data[(code, su)], su), su, maintenant)
            else:
                sup = None
            ch, cl = ContexteHtf(htf, cfg_s, hu, sup), ContexteLtf(ltf, cfg_s, lu)
            spread = spread_pour(code, cfg_s, cl)
            # les TS encore « vivantes » : la dernière bougie htf terminée et celles dont la fenêtre court encore
            for i in range(max(1, len(htf) - 2 - cfg_s["entree"]["fenetre"]), len(htf)):
                crt = detecter_crt(htf, i, cfg_s, ch.atr, hu)
                if crt is None:
                    continue
                conf = confluences(crt, ch)
                if not (filtres_ok(conf, cfg_s["filtres"]["obligatoires"]) and regles_htf_ok(conf, cfg_s)):
                    continue
                cle = f"{code}|{hu}>{lu}|{crt.epoch_ts}"
                ts_recente = maintenant - (crt.epoch_ts + GRAN[hu]) < GRAN[hu]
                if hu in cfg["alerte_setup"] and f"{cle}|setup" not in envoyes and ts_recente:
                    envoyes[f"{cle}|setup"] = maintenant
                    msg = message_setup(nom, s, crt, conf)
                    produits.append(msg)
                    if envoyer and not premier:
                        _envoyer_graphique(cfg, ltf, crt, None, msg, f"{nom} — CRT {hu} formé ({crt.nom_sens})")
                ent, raison = chercher_entree(crt, cl, cfg_s, spread)
                if ent is None or f"{cle}|entree" in envoyes:
                    continue
                envoyes[f"{cle}|entree"] = maintenant
                # pas d'entrée périmée (GitHub ne passe que toutes les 15 min environ)
                recente = maintenant - (ent.epoch + GRAN[lu]) < max(2 * GRAN[lu], 1800)
                msg = message_entree(nom, s, crt, ent, conf, cfg_s["gestion"]["sortie"])
                produits.append(msg)
                if not premier and recente:
                    publier(etat, code, s, crt, ent, maintenant)     # pour le robot MT5 (mt5/CRTBot.mq5)
                if envoyer and not premier and recente:
                    _envoyer_graphique(cfg, ltf, crt, ent, msg, f"{crt.nom_sens} {nom} — CRT {hu} / entrée {lu}")
    return produits


# ------------------------------------------------------------------ signaux pour le robot MT5
FICHIER_LIVE = RACINE / "live" / "signaux.csv"
ENTETE_LIVE = "id;symbole;sens;type;prix;sl;tp;emis;expire;annule;setup"


def publier(etat: dict, code: str, s: dict, crt, ent, maintenant: float) -> None:
    """Ajoute un signal d'entrée à la liste lue par le robot MT5 (une ligne par CRT, jamais deux fois)."""
    ident = f"{s['htf']}{s['ltf']}_{crt.epoch_ts}"
    pub = etat.setdefault("publies", [])
    if any(x["id"] == ident for x in pub):
        return
    # ordre limite : annulé si le prix atteint la première cible hors liquidité (en pratique le CRM) avant d'être pris
    annule = next((v for n, v in ent.cibles if not n.startswith(("liquidité", "equal"))), ent.tp) if ent.limite else 0.0
    pub.append({"id": ident, "symbole": code, "sens": "BUY" if crt.sens > 0 else "SELL",
                "type": "LIMIT" if ent.limite else "MARKET", "prix": ent.prix, "sl": ent.sl, "tp": ent.tp,
                "emis": int(ent.epoch + GRAN[s["ltf"]]), "expire": int(ent.expire or 0), "annule": annule,
                "setup": f"CRT {s['htf']}/{s['ltf']}" + (f" {s['nom']}" if s.get("nom") else "")})


def ecrire_live(etat: dict, maintenant: float | None = None) -> Path:
    """Écrit live/signaux.csv : les signaux des 3 derniers jours, du plus ancien au plus récent."""
    maintenant = time.time() if maintenant is None else maintenant
    pub = [x for x in etat.get("publies", []) if x["emis"] >= maintenant - 3 * 86400]
    etat["publies"] = pub
    lignes = [ENTETE_LIVE]
    for x in sorted(pub, key=lambda x: x["emis"]):
        lignes.append(";".join([x["id"], x["symbole"], x["sens"], x["type"], f"{x['prix']:.5f}", f"{x['sl']:.5f}",
                                f"{x['tp']:.5f}", str(x["emis"]), str(x["expire"]), f"{x['annule']:.5f}", x["setup"]]))
    FICHIER_LIVE.parent.mkdir(exist_ok=True)
    FICHIER_LIVE.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return FICHIER_LIVE


def _envoyer_graphique(cfg: dict, ltf, crt, ent, msg: str, titre: str) -> None:
    try:
        from crt.graphique import dessiner
        with tempfile.TemporaryDirectory() as d:
            f = dessiner(ltf, crt, ent, titre, Path(d) / "signal.png")
            notifier.photo(cfg, f, msg)
    except Exception:  # noqa: BLE001
        log.exception("graphique impossible : envoi du texte seul")
        notifier.texte(cfg, msg)


def brancher_telegram(cfg: dict) -> None:
    jeton = cfg.get("telegram_token") or input("Colle le jeton donné par @BotFather : ").strip()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{jeton}/getUpdates", timeout=20) as r:
            upd = json.loads(r.read().decode())
    except Exception:  # noqa: BLE001
        raise SystemExit("Jeton refusé par Telegram : vérifie-le (copie-colle exacte depuis @BotFather).")
    chats = [u[k]["chat"]["id"] for u in upd.get("result", []) for k in ("message", "edited_message") if k in u]
    if not chats:
        raise SystemExit("Aucun message reçu : ouvre ton bot dans Telegram, appuie sur Démarrer, puis relance.")
    local = json.loads(FICHIER.read_text(encoding="utf-8")) if FICHIER.exists() else {}
    local.update(telegram_token=jeton, telegram_chat_id=str(chats[-1]))
    FICHIER.write_text(json.dumps(local, indent=1, ensure_ascii=False), encoding="utf-8")
    cfg.update(local)
    print("Telegram branché, message d'essai :",
          "envoyé" if notifier.texte(cfg, "✅ Bot CRT branché : les signaux arriveront ici.") else "ÉCHEC")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    for opt in ("passage", "continu", "once", "test", "telegram"):
        g.add_argument(f"--{opt}", action="store_true")
    a = ap.parse_args()
    cfg = charger()
    if a.test:
        ok = notifier.texte(cfg, "🔔 Essai du bot CRT : Telegram fonctionne.")
        raise SystemExit(0 if ok else 1)
    if a.telegram:
        return brancher_telegram(cfg)
    if a.once:
        msgs = passage(cfg, {"envoyes": {}}, envoyer=False)
        print("\n\n".join(msgs) if msgs else "Aucun CRT en cours.")
        return
    if a.passage:
        etat = charger_etat()
        msgs = passage(cfg, etat)
        ecrire_live(etat)
        passage_auto(cfg, etat, lambda t: notifier.texte(cfg, t))   # trading démo (si DERIV_TOKEN est configuré)
        sauver_etat(etat)
        log.info("passage terminé : %d message(s)", len(msgs))
        return
    if a.continu:
        etat = charger_etat()
        while True:
            try:
                passage(cfg, etat)
                ecrire_live(etat)
                passage_auto(cfg, etat, lambda t: notifier.texte(cfg, t))
                sauver_etat(etat)
            except Exception:  # noqa: BLE001
                log.exception("erreur pendant le passage : nouvel essai dans une minute")
            time.sleep(60)
    ap.print_help()


if __name__ == "__main__":
    main()
