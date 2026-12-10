"""Sonde : que propose Deriv en multipliers sur l'or ? (API publique, aucun compte)"""
import asyncio, json, websockets
URL = "wss://api.derivws.com/trading/v1/options/ws/public"
async def q(ws, req):
    await ws.send(json.dumps(req)); return json.loads(await asyncio.wait_for(ws.recv(), 30))
async def main():
    async with websockets.connect(URL, open_timeout=30) as ws:
        r = await q(ws, {"contracts_for": "frxXAUUSD"})
        if "error" in r:
            print("contracts_for erreur", r["error"]); r = await q(ws, {"contracts_for": "frxXAUUSD", "currency": "USD"})
        cf = r.get("contracts_for", {})
        for c in cf.get("available", []):
            if "MULT" in c.get("contract_type", ""):
                print("CONTRAT", json.dumps(c)[:1500])
        if "error" in r: print("ERREUR", r["error"])
        print("TYPES", sorted({c.get("contract_type") for c in cf.get("available", [])}))
        for m in (10, 50, 100, 200, 400):
            p = await q(ws, {"proposal": 1, "amount": 10, "basis": "stake", "contract_type": "MULTUP", "currency": "USD",
                             "multiplier": m, "underlying_symbol": "frxXAUUSD", "limit_order": {"stop_loss": 5, "take_profit": 8}})
            print("PROPOSAL", m, json.dumps(p)[:1800])
        a = await q(ws, {"active_symbols": "brief"})
        print("ACTIF", [s for s in a.get("active_symbols", []) if "XAU" in json.dumps(s)][:3])
asyncio.run(main())
