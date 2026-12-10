"""Sonde : Deriv accepte-t-il les positions calculées par le bot ? (devis public, aucun achat, aucun compte)"""
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import websockets
from crt.execution import ErreurDeriv, taille_position
URL = "wss://api.derivws.com/trading/v1/options/ws/public"
async def q(ws, req):
    await ws.send(json.dumps(req)); return json.loads(await asyncio.wait_for(ws.recv(), 30))
async def main():
    async with websockets.connect(URL, open_timeout=30) as ws:
        p = await q(ws, {"proposal": 1, "amount": 10, "basis": "stake", "contract_type": "MULTUP", "currency": "USD",
                         "multiplier": 100, "underlying_symbol": "frxXAUUSD"})
        spot = float(p["proposal"]["spot"]); print("SPOT", spot)
        ok = 0
        for sens in (1, -1):
            for d in (8, 15, 25, 34):
                for risque in (20, 100, 500):
                    sl, tp = spot - sens * d, spot + sens * 1.5 * d
                    try:
                        pos = taille_position(sens, spot, sl, tp, risque)
                    except ErreurDeriv as e:
                        print("REFUS LOCAL", sens, d, risque, e); continue
                    r = await q(ws, {"proposal": 1, "amount": pos["mise"], "basis": "stake", "currency": "USD",
                                     "contract_type": pos["contrat"], "multiplier": pos["multiplicateur"],
                                     "underlying_symbol": "frxXAUUSD",
                                     "limit_order": {"stop_loss": pos["stop_loss"], "take_profit": pos["take_profit"]}})
                    if "error" in r:
                        print("ERREUR DERIV", sens, d, risque, pos, r["error"]); continue
                    lo = r["proposal"]["limit_order"]
                    print("OK", "ACHAT" if sens > 0 else "VENTE", f"SL à {d}$ risque {risque}$ ->", pos,
                          "| Deriv place SL à", lo["stop_loss"]["value"], "TP à", lo["take_profit"]["value"],
                          "coupure à", lo["stop_out"]["value"], "| attendu SL", round(sl, 2), "TP", round(tp, 2))
                    ok += 1
        print("ACCEPTES", ok)
asyncio.run(main())
