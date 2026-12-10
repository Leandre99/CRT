"""Trading automatique sur le compte démo, piloté depuis Telegram.

Commandes (seulement depuis ta discussion, TELEGRAM_CHAT_ID) : /demarrer, /arreter, /etat.
Arrêté au premier lancement. À chaque passage (toutes les 5 minutes avec l'horloge Cloudflare) :
  1. lit les commandes Telegram ;
  2. si le trading est en marche, traite les signaux publiés par le bot (etat["publies"]) :
     - entrée au marché : ouverte si le signal a moins de `age_max_min` minutes et que le prix n'est pas parti trop loin ;
     - ordre limite : Deriv n'a pas d'ordre limite sur les multipliers, donc le bot surveille les bougies M1 et ouvre
       au marché dès que le prix touche le niveau ; annulé si le prix atteint d'abord le niveau d'annulation (CRM)
       ou à l'expiration ;
  3. suit les positions ouvertes et annonce leur fermeture (TP, SL) avec le résultat et le solde.
Les signaux émis avant /demarrer ne sont jamais exécutés.

Tout ce qui parle au réseau est passé en paramètre (`courtier`, `bougies_m1`, `envoyer`) : testable sans Deriv.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.request

log = logging.getLogger("crt.automate")


# ------------------------------------------------------------------ Telegram : commandes
def lire_commandes(cfg: dict, etat: dict) -> list[str]:
    """Nouvelles commandes reçues depuis ta discussion (getUpdates, avec mémoire de la position de lecture)."""
    jeton, chat = cfg.get("telegram_token"), str(cfg.get("telegram_chat_id", ""))
    if not (jeton and chat):
        return []
    url = f"https://api.telegram.org/bot{jeton}/getUpdates?timeout=0&offset={etat.get('tg_offset', 0) + 1}"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            upd = json.loads(r.read().decode())
    except Exception as e:  # noqa: BLE001
        log.warning("Telegram : lecture des commandes impossible (%s)", str(e).replace(jeton, "***"))
        return []
    out = []
    for u in upd.get("result", []):
        etat["tg_offset"] = max(etat.get("tg_offset", 0), int(u["update_id"]))
        m = u.get("message") or u.get("edited_message") or {}
        if str(m.get("chat", {}).get("id")) == chat and m.get("text"):
            out.append(m["text"])
    return out


def normaliser(texte: str) -> str:
    t = texte.strip().lower().split()[0] if texte.strip() else ""
    t = t.split("@")[0]
    for a, b in (("é", "e"), ("è", "e"), ("ê", "e"), ("ê", "e")):
        t = t.replace(a, b)
    return t


# ------------------------------------------------------------------ automate
def _ordres(etat: dict) -> dict:
    return etat.setdefault("ordres", {})


def appliquer_commandes(commandes: list[str], etat: dict, maintenant: float, etat_compte, envoyer) -> None:
    auto = etat.setdefault("auto", {"en_marche": False, "depuis": 0})
    for c in commandes:
        cmd = normaliser(c)
        if cmd == "/demarrer":
            auto.update(en_marche=True, depuis=maintenant)
            for x in etat.get("publies", []):           # rien d'avant le démarrage
                _ordres(etat).setdefault(x["id"], {"statut": "avant_demarrage"})
            envoyer("▶️ Trading automatique DÉMARRÉ sur le compte démo. Les prochains signaux seront pris.")
        elif cmd == "/arreter":
            auto["en_marche"] = False
            attente = [i for i, o in _ordres(etat).items() if o.get("statut") == "attente"]
            for i in attente:
                _ordres(etat)[i]["statut"] = "annule_arret"
            envoyer("⏹ Trading automatique ARRÊTÉ. Plus aucune position ne sera prise"
                    + (f" ({len(attente)} ordre(s) en attente annulé(s))" if attente else "")
                    + ". Les positions ouvertes gardent leur SL et leur TP.")
        elif cmd == "/etat":
            envoyer(etat_compte())


def traiter_signaux(etat: dict, cfg: dict, maintenant: float, courtier, bougies_m1, envoyer) -> None:
    """Exécute ou annule les signaux publiés, selon le prix (bougies M1) et l'heure."""
    auto = etat.get("auto", {})
    if not auto.get("en_marche"):
        return
    px = cfg["execution"]
    for sig in sorted(etat.get("publies", []), key=lambda x: x["emis"]):
        o = _ordres(etat).setdefault(sig["id"], {"statut": "nouveau"})
        if o["statut"] not in ("nouveau", "attente"):
            continue
        if sig["emis"] < auto.get("depuis", 0) - 60 and o["statut"] == "nouveau" and sig["type"] == "MARKET":
            o["statut"] = "avant_demarrage"
            continue
        sens = 1 if sig["sens"] == "BUY" else -1
        nom = f"{'ACHAT' if sens > 0 else 'VENTE'} or ({sig['setup']})"
        if sig["type"] == "MARKET":
            if maintenant - sig["emis"] > px["age_max_min"] * 60:
                o["statut"] = "trop_tard"
                envoyer(f"⏭ {nom} : signal trop ancien ({int((maintenant - sig['emis']) // 60)} min), pas de position.")
                continue
            _ouvrir(o, sig, sens, nom, courtier, px, envoyer, maintenant, etat)
            continue
        # ordre limite simulé : a-t-on touché le niveau d'entrée, le niveau d'annulation, ou expiré ?
        o["statut"] = "attente"
        m1 = bougies_m1(sig["symbole"], sig["emis"])
        touche, annule = None, None
        for b in m1:
            if sig["expire"] and b["epoch"] >= sig["expire"]:
                break
            if sig["annule"] and ((b["low"] <= sig["annule"]) if sens < 0 else (b["high"] >= sig["annule"])):
                annule = b["epoch"]
                break
            if (b["high"] >= sig["prix"]) if sens < 0 else (b["low"] <= sig["prix"]):
                touche = b["epoch"]
                break
        if touche is not None:
            if maintenant - (touche + 60) > px["age_max_min"] * 60:
                o["statut"] = "trop_tard"
                envoyer(f"⏭ {nom} : niveau {sig['prix']:.2f} touché il y a trop longtemps, pas de position.")
                continue
            _ouvrir(o, sig, sens, nom, courtier, px, envoyer, maintenant, etat)
        elif annule is not None:
            o["statut"] = "annule"
            envoyer(f"✖️ {nom} : ordre limite {sig['prix']:.2f} annulé (le prix a atteint {sig['annule']:.2f} sans revenir).")
        elif sig["expire"] and maintenant >= sig["expire"]:
            o["statut"] = "expire"
            envoyer(f"⌛ {nom} : ordre limite {sig['prix']:.2f} expiré sans être touché.")


def _ouvrir(o: dict, sig: dict, sens: int, nom: str, courtier, px: dict, envoyer, maintenant: float,
            etat: dict | None = None) -> None:
    ouvertes = sum(1 for x in (etat or {}).get("ordres", {}).values() if x.get("statut") == "ouvert")
    if ouvertes >= px["positions_max"]:
        o.update(statut="saute", raison="positions max")
        envoyer(f"⚠️ {nom} : position NON prise : déjà {ouvertes} position(s) ouverte(s) (maximum {px['positions_max']}).")
        return
    try:
        r = courtier.ouvrir(sens, sig["sl"], sig["tp"], px["risque_pct"],
                            signal_prix=sig["prix"], ecart_max_r=px["ecart_max_r"])
    except Exception as e:  # noqa: BLE001  (ErreurDeriv ou réseau)
        o.update(statut="saute", raison=str(e))
        envoyer(f"⚠️ {nom} : position NON prise : {e}")
        return
    o.update(statut="ouvert", contract_id=r["contract_id"], ouvert_le=maintenant, mise=r["mise"],
             risque=r["risque"], devise=r["devise"])
    envoyer(f"✅ {nom} : position PRISE sur le compte démo\n"
            f"Prix : {r['prix']:.2f} | SL {sig['sl']:.2f} | TP {sig['tp']:.2f} (R:R {r['rr']:.1f})\n"
            f"Mise {r['mise']:.2f} {r['devise']} x{r['multiplicateur']} — risque {r['risque']:.2f} {r['devise']} "
            f"({px['risque_pct']:g} %)\nSolde : {r['solde']:.2f} {r['devise']}")


def suivre_positions(etat: dict, courtier, envoyer) -> None:
    """Annonce les positions fermées (TP, SL ou autre) depuis le dernier passage."""
    ouvertes = {o["contract_id"]: (i, o) for i, o in _ordres(etat).items() if o.get("statut") == "ouvert"}
    if not ouvertes:
        return
    encore = courtier.ouverts()
    fermees = {cid: v for cid, v in ouvertes.items() if cid not in encore}
    if not fermees:
        return
    hist = courtier.fermes(min(o["ouvert_le"] for _, o in fermees.values()) - 3600)
    solde, devise = courtier.solde()
    for cid, (i, o) in fermees.items():
        h = hist.get(cid)
        if h is None:
            continue                                        # pas encore dans l'historique : au prochain passage
        res = h["vente"] - h["achat"]
        o.update(statut="ferme", resultat=round(res, 2))
        r_mult = res / o["risque"] if o.get("risque") else 0
        quoi = "TP touché 🎯" if res > 0 else "SL touché"
        envoyer(f"{'🟩' if res > 0 else '🟥'} Position fermée ({quoi}) : {res:+.2f} {devise} ({r_mult:+.1f} R)\n"
                f"Solde : {solde:.2f} {devise}")


def texte_etat(etat: dict, cfg: dict, courtier) -> str:
    auto = etat.get("auto", {})
    lignes = [f"Trading automatique : {'EN MARCHE ▶️' if auto.get('en_marche') else 'ARRÊTÉ ⏹ (envoie /demarrer)'}"]
    try:
        solde, devise = courtier.solde()
        lignes.append(f"Compte démo {courtier.compte_id()} : {solde:.2f} {devise}")
    except Exception as e:  # noqa: BLE001
        lignes.append(f"Compte Deriv : connexion impossible ({e})")
    ordres = _ordres(etat)
    ouv = [o for o in ordres.values() if o.get("statut") == "ouvert"]
    att = [i for i, o in ordres.items() if o.get("statut") == "attente"]
    fermes = [o for o in ordres.values() if o.get("statut") == "ferme"]
    lignes.append(f"Positions ouvertes : {len(ouv)} | ordres limites en attente : {len(att)}")
    if fermes:
        gains = sum(o["resultat"] for o in fermes)
        gagnants = sum(o["resultat"] > 0 for o in fermes)
        lignes.append(f"Trades fermés : {len(fermes)} ({gagnants} gagnants), résultat {gains:+.2f}")
    lignes.append(f"Risque par trade : {cfg['execution']['risque_pct']:g} % du solde")
    return "\n".join(lignes)


# ------------------------------------------------------------------ branchement réel (Deriv + API publique)
class Courtier:
    """Adaptateur synchrone autour de crt.execution (une connexion par appel)."""

    def __init__(self, cfg: dict):
        from .execution import Deriv

        self.deriv = Deriv(cfg.get("deriv_token", ""), cfg.get("deriv_app_id", ""), cfg.get("deriv_compte"))
        self._compte = None

    def _run(self, coro_fn):
        import asyncio

        async def go():
            async with self.deriv.session() as s:
                self._compte = s.compte.get("account_id")
                return await coro_fn(s)
        return asyncio.run(go())

    def compte_id(self) -> str:
        return self._compte or "?"

    def solde(self):
        return self._run(lambda s: s.solde())

    def ouvrir(self, *a, **k):
        return self._run(lambda s: s.ouvrir(*a, **k))

    def ouverts(self):
        return self._run(lambda s: s.ouverts())

    def fermes(self, depuis):
        return self._run(lambda s: s.fermes(depuis))


def bougies_m1_deriv(code: str, depuis: int) -> list[dict]:
    from .data import telecharger, terminees

    df = terminees(telecharger(code, "M1", depuis=int(depuis) - 60), "M1")
    return df[df["epoch"] >= int(depuis)].to_dict("records")


def passage_auto(cfg: dict, etat: dict, envoyer, maintenant: float | None = None) -> None:
    """Un passage complet : commandes Telegram, signaux, suivi des positions."""
    maintenant = time.time() if maintenant is None else maintenant
    if not (cfg.get("deriv_token") and cfg.get("deriv_app_id")):
        return                                              # trading automatique non configuré
    courtier = Courtier(cfg)
    commandes = lire_commandes(cfg, etat)
    appliquer_commandes(commandes, etat, maintenant, lambda: texte_etat(etat, cfg, courtier), envoyer)
    try:
        traiter_signaux(etat, cfg, maintenant, courtier, bougies_m1_deriv, envoyer)
        suivre_positions(etat, courtier, envoyer)
    except Exception as e:  # noqa: BLE001
        log.exception("trading automatique : erreur")
        envoyer(f"⚠️ Trading automatique : erreur pendant le passage ({e}). Nouvel essai au prochain passage.")
