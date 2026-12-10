"""Passage des ordres sur un compte DÉMO Deriv : multipliers sur l'or (MULTUP / MULTDOWN).

Connexion (API Deriv, https://developers.deriv.com) :
  1. GET  /trading/v1/options/accounts            -> on prend le compte de type "demo" ;
  2. POST /trading/v1/options/accounts/{id}/otp   -> adresse WebSocket à usage unique ;
     le module REFUSE toute adresse qui n'est pas /ws/demo : il ne peut pas toucher un compte réel ;
  3. sur ce WebSocket : balance, proposal, buy, portfolio, profit_table.
Secrets : DERIV_TOKEN (jeton personnel avec le droit « trade ») et DERIV_APP_ID (identifiant de ton application).

Taille de position : la perte au SL vaut `risque` (ex. 1 % du solde). Un multiplier coupe la position quand la perte
atteint la mise : on choisit donc le plus grand multiplicateur qui garde le SL avant ce point, puis la mise qui fait
perdre exactement `risque` au SL. Le SL et le TP sont envoyés à Deriv en montants (limit_order).
"""
from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request

REST = "https://api.derivws.com"
SYMBOLE = "frxXAUUSD"
MULTIPLICATEURS = (100, 200, 300, 500, 800)       # proposés par Deriv sur l'or (vérifié le 10/12/2026)
MISE_MIN, MISE_MAX = 1.0, 2000.0
COMMISSION = 0.00012                               # 0,012 % de mise x multiplicateur (mesuré sur Deriv le 10/12/2026)


class ErreurDeriv(Exception):
    pass


# ------------------------------------------------------------------ calcul de la position (sans réseau)
def taille_position(sens: int, spot: float, sl: float, tp: float, risque: float,
                    multiplicateurs=MULTIPLICATEURS, mise_min: float = MISE_MIN, mise_max: float = MISE_MAX,
                    marge: float = 0.95, commission: float = COMMISSION) -> dict:
    """Multiplicateur, mise et montants SL / TP pour perdre `risque` au SL et viser le TP.
    sens : +1 achat (MULTUP), -1 vente (MULTDOWN). Lève ErreurDeriv avec la raison si c'est impossible.
    Deriv compte : résultat = mise x multiplicateur x (variation / prix d'entrée) - mise x multiplicateur x commission,
    et coupe la position quand la perte atteint la mise."""
    d = (spot - sl) * sens
    gain = (tp - spot) * sens
    if d <= 0:
        raise ErreurDeriv("le prix a déjà dépassé le SL")
    if gain <= 0:
        raise ErreurDeriv("le prix a déjà dépassé le TP")
    perte_unitaire = d / spot + commission              # perte au SL pour 1 $ de mise x 1 de multiplicateur
    possibles = [m for m in multiplicateurs if m * perte_unitaire <= marge]
    if not possibles:
        raise ErreurDeriv(f"SL trop loin ({d:.2f}) : même avec le multiplicateur x{min(multiplicateurs)}, "
                          f"Deriv couperait la position avant")
    for m in sorted(possibles, reverse=True):          # le plus grand multiplicateur = la plus petite mise
        mise = round(risque / (m * perte_unitaire), 2)
        if mise_min <= mise <= mise_max:
            break
    else:
        m = max(possibles)
        mise = round(risque / (m * perte_unitaire), 2)
        raise ErreurDeriv(f"mise de {mise:.2f} hors des limites de Deriv ({mise_min:g} à {mise_max:g})")
    stop_loss = round(mise * m * perte_unitaire, 2)
    take_profit = round(mise * m * (gain / spot - commission), 2)
    if take_profit <= 0:
        raise ErreurDeriv("TP trop proche : la commission mange tout le gain")
    if stop_loss > mise:
        raise ErreurDeriv("SL au-delà du seuil où Deriv coupe la position")
    return {"contrat": "MULTUP" if sens > 0 else "MULTDOWN", "multiplicateur": m, "mise": mise,
            "stop_loss": stop_loss, "take_profit": take_profit, "risque": stop_loss, "rr": round(gain / d, 2)}


# ------------------------------------------------------------------ connexion
class Deriv:
    def __init__(self, jeton: str, app_id: str, compte: str | None = None):
        if not (jeton and app_id):
            raise ErreurDeriv("DERIV_TOKEN ou DERIV_APP_ID manquant")
        self.jeton, self.app_id, self.compte = jeton.strip(), str(app_id).strip(), (compte or "").strip() or None

    def _rest(self, methode: str, chemin: str) -> dict:
        req = urllib.request.Request(REST + chemin, method=methode, data=b"{}" if methode == "POST" else None,
                                     headers={"Authorization": f"Bearer {self.jeton}", "Deriv-App-ID": self.app_id,
                                              "Content-Type": "application/json", "User-Agent": "crt-bot"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            corps = e.read().decode(errors="replace")[:300]
            raise ErreurDeriv(f"Deriv {chemin} : HTTP {e.code} {corps}".replace(self.jeton, "***")) from None

    def compte_demo(self) -> dict:
        comptes = self._rest("GET", "/trading/v1/options/accounts").get("data", [])
        if self.compte:
            c = next((c for c in comptes if c.get("account_id") == self.compte), None)
            if c is None:
                raise ErreurDeriv(f"compte {self.compte} introuvable avec ce jeton")
            if c.get("account_type") != "demo":
                raise ErreurDeriv(f"le compte {self.compte} n'est pas un compte démo : refusé")
            return c
        demos = [c for c in comptes if c.get("account_type") == "demo" and c.get("status", "active") == "active"]
        if not demos:
            raise ErreurDeriv("aucun compte démo Options actif avec ce jeton (crée-le dans ton espace Deriv)")
        return demos[0]

    def adresse_ws(self) -> tuple[str, dict]:
        c = self.compte_demo()
        url = self._rest("POST", f"/trading/v1/options/accounts/{c['account_id']}/otp").get("data", {}).get("url", "")
        if "/ws/demo" not in url:                       # garde-fou : jamais de compte réel
            raise ErreurDeriv("Deriv n'a pas renvoyé une connexion démo : refusé")
        return url, c

    def session(self) -> "Session":
        return Session(self)


class Session:
    """Connexion WebSocket authentifiée (compte démo) : `async with deriv.session() as s: await s.req({...})`."""

    def __init__(self, deriv: Deriv):
        self.deriv = deriv
        self.ws = None
        self.n = 0
        self.compte: dict = {}

    async def __aenter__(self) -> "Session":
        import websockets

        url, self.compte = self.deriv.adresse_ws()
        self.ws = await websockets.connect(url, open_timeout=30, close_timeout=5, max_size=2 ** 24)
        return self

    async def __aexit__(self, *exc) -> None:
        if self.ws is not None:
            await self.ws.close()

    async def req(self, demande: dict) -> dict:
        self.n += 1
        await self.ws.send(json.dumps(dict(demande, req_id=self.n)))
        while True:
            r = json.loads(await asyncio.wait_for(self.ws.recv(), 30))
            if r.get("req_id") == self.n:
                if "error" in r:
                    raise ErreurDeriv(f"{r['error'].get('code')} : {r['error'].get('message')}")
                return r

    async def solde(self) -> tuple[float, str]:
        b = (await self.req({"balance": 1}))["balance"]
        return float(b["balance"]), b.get("currency", "USD")

    async def ouvrir(self, sens: int, sl: float, tp: float, risque_pct: float, signal_prix: float | None = None,
                     ecart_max_r: float = 0.5) -> dict:
        """Ouvre la position au prix du moment ; renvoie le détail, ou lève ErreurDeriv avec la raison."""
        solde, devise = await self.solde()
        risque = solde * risque_pct / 100
        # premier devis pour connaître le prix actuel, puis calcul de la position sur ce prix
        essai = await self.req({"proposal": 1, "amount": 10, "basis": "stake", "currency": devise,
                                "contract_type": "MULTUP" if sens > 0 else "MULTDOWN", "multiplier": 100,
                                "underlying_symbol": SYMBOLE})
        spot = float(essai["proposal"]["spot"])
        if signal_prix is not None:
            d0 = abs(signal_prix - sl)
            if (spot - signal_prix) * sens > ecart_max_r * d0:
                raise ErreurDeriv(f"le prix est parti trop loin depuis le signal ({spot:.2f} au lieu de {signal_prix:.2f})")
        pos = taille_position(sens, spot, sl, tp, risque)
        prop = await self.req({"proposal": 1, "amount": pos["mise"], "basis": "stake", "currency": devise,
                               "contract_type": pos["contrat"], "multiplier": pos["multiplicateur"],
                               "underlying_symbol": SYMBOLE,
                               "limit_order": {"stop_loss": pos["stop_loss"], "take_profit": pos["take_profit"]}})
        p = prop["proposal"]
        achat = (await self.req({"buy": p["id"], "price": float(p["ask_price"])}))["buy"]
        return {**pos, "contract_id": int(achat["contract_id"]), "prix": float(p.get("spot", spot)),
                "devise": devise, "solde": float(achat.get("balance_after", solde)), "achat": float(achat["buy_price"])}

    async def ouverts(self) -> set[int]:
        r = await self.req({"portfolio": 1, "contract_type": ["MULTUP", "MULTDOWN"]})
        return {int(c["contract_id"]) for c in r.get("portfolio", {}).get("contracts", [])}

    async def fermes(self, depuis: int) -> dict[int, dict]:
        r = await self.req({"profit_table": 1, "date_from": str(int(depuis)), "limit": 100, "sort": "DESC",
                            "contract_type": ["MULTUP", "MULTDOWN"]})
        out = {}
        for t in r.get("profit_table", {}).get("transactions", []):
            if t.get("contract_id") is not None:
                out[int(t["contract_id"])] = {"achat": float(t.get("buy_price", 0)),
                                              "vente": float(t.get("sell_price", 0)),
                                              "fin": t.get("sell_time")}
        return out
