import asyncio, json, sys, time, websockets, pandas as pd
URL="wss://api.derivws.com/trading/v1/options/ws/public"
async def get(sym, jours):
    fin=int(time.time()); debut=fin-jours*86400; out=[]
    async with websockets.connect(URL,max_size=2**24,open_timeout=30) as ws:
        e=fin
        while e>debut:
            for essai in range(5):
                await ws.send(json.dumps({"ticks_history":sym,"end":e,"count":5000,"style":"candles","granularity":60}))
                r=json.loads(await asyncio.wait_for(ws.recv(),60))
                if 'error' not in r: break
                print(sym,r['error']['message']); await asyncio.sleep(10)
            c=r.get('candles',[])
            if not c: break
            out=c+out
            if c[0]['epoch']>=e: break
            e=c[0]['epoch']-1; await asyncio.sleep(1)
    df=pd.DataFrame(out).drop_duplicates('epoch').sort_values('epoch'); df=df[df.epoch>=debut]
    df.to_csv(f'{sym}_M1.csv',index=False); print(sym,len(df),'bougies',pd.to_datetime(df.epoch.min(),unit='s'),'->',pd.to_datetime(df.epoch.max(),unit='s'))
for s in sys.argv[2:]: asyncio.run(get(s,int(sys.argv[1])))
