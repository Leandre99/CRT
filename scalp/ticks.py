import asyncio, json, sys, time, websockets, pandas as pd
URL="wss://api.derivws.com/trading/v1/options/ws/public"
async def get(sym, heures):
    fin=int(time.time()); debut=fin-heures*3600; out=[]
    async with websockets.connect(URL,max_size=2**24,open_timeout=30) as ws:
        e=fin
        while e>debut:
            await ws.send(json.dumps({"ticks_history":sym,"end":e,"count":5000,"style":"ticks"}))
            r=json.loads(await asyncio.wait_for(ws.recv(),60))
            if 'error' in r: print(sym,r['error']['message']); break
            t=r['history']['times']; p=r['history']['prices']
            if not t: break
            out=list(zip(t,p))+out
            if t[0]>=e: break
            e=t[0]-1
    df=pd.DataFrame(out,columns=['t','p']).drop_duplicates('t'); df=df[df.t>=debut]
    df.to_csv(f'{sym}.csv',index=False); print(sym,len(df),'ticks', pd.to_datetime(df.t.min(),unit='s'),'->',pd.to_datetime(df.t.max(),unit='s'))
for s in sys.argv[2:]: asyncio.run(get(s,int(sys.argv[1])))
