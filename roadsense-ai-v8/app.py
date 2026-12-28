"""RoadSense AI, Phase 1. Routing + reports + live updates."""
import math, os, sqlite3, time
from contextlib import asynccontextmanager
from pathlib import Path
import networkx as nx
import construction
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, UploadFile
from PIL import UnidentifiedImageError
import detector, collector, asyncio, search, spatial, roads, routing
from fastapi.staticfiles import StaticFiles
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
G = None
db = collector.connect()
# type: (damage, work, water) penalty, each 0..1
TYPES = {"pothole":(.6,0,0), "damage":(.8,0,0), "construction":(0,.7,0),
         "waterlogging":(0,0,.8), "closure":(0,1,0), "diversion":(0,.3,0)}
# profile weights for (damage, work, water)
PROFILES = {"fastest":(.1,.5,.5), "smoothest":(3,1,1), "reliable":(.5,3,3)}
SPEED = {"car":1, "motorcycle":1, "auto":.7, "bus":.75, "truck":.7, "emergency":1.2}

def load_graph():
    return roads.load()

def engine():
    if not hasattr(G,'router'): G.router=routing.Router(G)
    return G.router

def incidents():
    out=[]; votes={}
    for a,k,c in db.execute('SELECT incident,kind,COUNT(*) FROM votes GROUP BY incident,kind'): votes.setdefault(a,{})[k]=c
    # Two fresh, distinct news publishers can corroborate a matching on-road report.
    corroborated=set()
    for u,v in db.execute("""SELECT i.u,i.v FROM incidents i JOIN evidence e ON e.incident=i.id
        WHERE i.status='active' AND i.source='news' AND i.type='closure' AND i.u IS NOT NULL
        AND e.published BETWEEN ? AND ? AND lower(e.publisher) NOT IN ('unknown','')
        GROUP BY i.u,i.v HAVING count(DISTINCT lower(e.publisher))>=2""",(time.time()-21600,time.time())):
        corroborated.add((u,v));corroborated.add((v,u))
    for r in db.execute("SELECT * FROM incidents WHERE status='active'"):
        i=dict(r)
        n=votes.get(i["id"],{})
        i["confidence"]=max(0,min(100,i["base"]+20*n.get("confirm",0)-25*n.get("dispute",0)))
        # RSS locations are estimates, even when quoting a government website.
        i["verified"]=i["confidence"]>=70 and (i["source"]!="news" or n.get("confirm",0)>=2)
        i["corroborated"]=bool(i["source"]=="community" and not i["simulated"] and i["type"]=="closure"
            and (i["u"],i["v"]) in corroborated and not n.get("dispute") and time.time()-i["created"]<21600)
        if i["corroborated"]:
            i["verified"]=True
            i["confidence"]=max(i["confidence"],70)
        i["outdated"]=i["source"] in("news","official") and time.time()-i["created"]>14*86400
        if i["outdated"]: i["verified"]=False
        i["state"]="stale" if i["outdated"] else "confirmed" if i["verified"] else "disputed" if n.get("dispute") else "probable" if i["source"]=="community" or i["confidence"]>=50 else "suspected"
        out.append(i)
    return out

def by_edge(avoid_works=True):
    stamp=db.execute("SELECT updated FROM work_layer WHERE id=1").fetchone()
    mapped=construction.overlay(G,works,stamp[0] if stamp else None) if avoid_works else {}
    m={k:list(v) for k,v in mapped.items()}
    for i in incidents():
        if i["outdated"] or i["u"] is None: continue
        e=(i["u"],i["v"]); m.setdefault(e,[]).append(i)
        if G.has_edge(e[1],e[0]): m.setdefault(e[::-1],[]).append(i)  # two-way road
    return m

def closed(items): return any(i["type"]=="closure" and i["verified"] for i in items)

def blocking(items): return any(i['type']=='closure' and i['state'] in('confirmed','probable') for i in items)

def path(a,b,vehicle,profile,inc):
    return engine().solve(a,b,vehicle,PROFILES[profile],inc,TYPES)

def steps(es):
    out=[]; prev=None
    for u,v in es:
        a,b=G[u][v]["pts"][0],G[u][v]["pts"][-1]
        head=math.degrees(math.atan2((b[1]-a[1])*math.cos(math.radians(a[0])),b[0]-a[0]))
        road=G[u][v].get("name","").split("|")[0].title() or "unnamed road"
        turn=0 if prev is None else (head-prev+180)%360-180; prev=head
        if out and out[-1]["road"]==road and abs(turn)<45: out[-1]["m"]+=G[u][v]["length"]; continue
        word="Start on" if not out else "Turn right onto" if turn>45 else "Turn left onto" if turn<-45 else "Continue onto"
        out.append({"text":word,"road":road,"m":G[u][v]["length"]})
    return out

def describe(nodes,vehicle,inc):
    es=list(zip(nodes,nodes[1:]))
    hit={i["id"]:i for e in es for i in inc.get(e,[])}.values()
    bad=[i for i in hit if i["type"] in("pothole","damage","waterlogging")]
    return {"warnings":[i["description"] or "Possible closure" for i in hit if blocking([i])],
      "steps":steps(es), "nodes":nodes, "segments":[G[u][v]["pts"] for u,v in es],
      "km":round(sum(G[u][v]["length"] for u,v in es)/1000,2),
      "min":round(sum(G[u][v]["time"] for u,v in es)/SPEED[vehicle]/60,1),
      "potholes":sum(i["type"]=="pothole" for i in hit),
      "construction":sum(i["type"]=="construction" for i in hit),
      "disruptions":len(hit),
      "quality":max(0,round(100-sum(.2*i["confidence"] for i in bad))) if bad else None,
      "reliability":round(100*math.prod(1-.003*i["confidence"] for i in hit)) if hit else None}

def nearest(lat,lon):
    if not (12.68<=lat<=13.135 and 80.015<=lon<=80.325):
        raise HTTPException(400,"Outside Chennai routing coverage. Choose both points inside the green boundary.")
    if not G.number_of_nodes(): raise HTTPException(503,"Road map not loaded. Restart with internet access.")
    e=spatial.near(G,lat,lon,.003) or spatial.near(G,lat,lon,.006)
    if not e: raise HTTPException(400,"Point is too far from a mapped road in the Chennai extract")
    return min(e[1:],key=lambda n:math.hypot(G.nodes[n]["lat"]-lat,G.nodes[n]["lon"]-lon))

def prepare():
    graph=load_graph()
    spatial.index(graph)
    stamp=db.execute("SELECT updated FROM work_layer WHERE id=1").fetchone()
    construction.overlay(graph,works,stamp[0] if stamp else None)
    graph.router=routing.Router(graph)
    return graph

async def init(app):
    global G
    if G is None:
        G=await asyncio.to_thread(prepare)
        # Older databases refer to simplified major-road segments.
        for row in db.execute("SELECT id,u,v,lat,lon FROM incidents WHERE status='active'").fetchall():
            if not G.has_edge(row['u'],row['v']):
                match=spatial.near(G,row['lat'],row['lon'],.00055)
                db.execute('UPDATE incidents SET u=?,v=? WHERE id=?',(*(match[1:] if match else (None,None)),row['id']))
        db.commit()
    spatial.index(G)
    engine()
    sched=None
    if os.getenv("ROADSENSE_COLLECT")!="0":
        loop=asyncio.get_running_loop(); sched=BackgroundScheduler()
        def job(name):
            collector.run(name,G); asyncio.run_coroutine_threadsafe(broadcast("changed"),loop)
        for name,(_,mins) in collector.JOBS.items():
            sched.add_job(job,"interval",args=[name],minutes=mins,id=name,next_run_time=datetime.now())
        sched.start()
    app.state.sched=sched
    app.state.ready=True
    await broadcast("ready")

@asynccontextmanager
async def life(app):
    app.state.ready=False
    app.state.error=None
    app.state.sched=None
    async def boot():
        try: await init(app)
        except Exception as e:
            import traceback
            traceback.print_exc()
            app.state.error=str(e)
    task=asyncio.create_task(boot())
    if G is not None: await task
    yield
    task.cancel()
    if app.state.sched: app.state.sched.shutdown(wait=False)

app=FastAPI(title="RoadSense AI",lifespan=life)
clients=set(); hits={}
@app.middleware("http")
async def loading(req,call_next):
    if not app.state.ready and req.url.path in {"/api/route","/api/reroute","/api/refresh","/api/incidents"} and (req.method=="POST" or req.url.path!="/api/incidents"):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail":app.state.error or "Preparing the Chennai road network…"},503)
    return await call_next(req)

@app.get("/api/ready")
def ready():return {"ready":app.state.ready,"error":app.state.error}
app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
db.execute("CREATE TABLE IF NOT EXISTS saved(name TEXT, kind TEXT, lat REAL, lon REAL, created REAL, UNIQUE(name,kind))")

class Place(BaseModel):
    name:str=Field(min_length=1,max_length=200); kind:str=Field(pattern="^(saved|recent)$")
    lat:float=Field(ge=-90,le=90); lon:float=Field(ge=-180,le=180)

@app.get("/api/search")
def find_place(q:str,submit:int=0):
    try: return search.search(q[:200],submit)
    except RuntimeError as e: raise HTTPException(503,str(e))

@app.get("/api/reverse")
def reverse(lat:float,lon:float):
    try: return {"address":search.reverse(lat,lon)}
    except Exception: raise HTTPException(503,"Address lookup unavailable")

@app.get("/api/saved")
def saved(): return [dict(r) for r in db.execute("SELECT * FROM saved ORDER BY kind DESC,created DESC LIMIT 12")]

@app.post("/api/saved")
def save(p:Place):
    db.execute("INSERT OR REPLACE INTO saved VALUES(?,?,?,?,?)",(p.name,p.kind,p.lat,p.lon,time.time())); db.commit(); return {"ok":True}

@app.get("/api/health")
def health():
    return {"database":collector.DB_PATH,"road_segments":len(engine().slot) if app.state.ready else 0,"geocoding":search.status,
      "ai_model_downloaded":detector.PATH.exists(),"sources":[dict(r) for r in db.execute("SELECT * FROM sources")]}

async def broadcast(event):
    for c in list(clients):
        try: await c.send_json({"event":event})
        except Exception: clients.discard(c)

def limit(req):
    k=req.client.host; now=time.time()
    hits[k]=[t for t in hits.get(k,[]) if now-t<60]+[now]
    if len(hits[k])>60: raise HTTPException(429,"Too many requests, wait a minute")

class Trip(BaseModel):
    avoid_works:bool=True
    start:tuple[float,float]; end:tuple[float,float]; vehicle:str=Field("car",pattern="^(car|motorcycle|auto|bus|truck|emergency)$")
class Reroute(BaseModel):
    avoid_works:bool=True
    remaining:list[int]=Field(min_length=2); vehicle:str=Field("car",pattern="^(car|motorcycle|auto|bus|truck|emergency)$"); profile:str=Field("fastest",pattern="^(fastest|smoothest|reliable)$")
class Report(BaseModel):
    type:str; lat:float=Field(ge=-90,le=90); lon:float=Field(ge=-180,le=180)
    user:str=Field(min_length=3,max_length=60); description:str=Field("",max_length=300)
    simulated:bool=False; u:int|None=None; v:int|None=None
class Vote(BaseModel):
    user:str=Field(min_length=3,max_length=60); kind:str=Field(pattern="^(confirm|dispute|reopen)$")

@app.get("/")
def home(): return FileResponse(ROOT/"static/index.html")

@app.post("/api/analyze")
def analyze(file:UploadFile,req:Request):
    limit(req)
    raw=file.file.read(8_000_001)
    if len(raw)>8_000_000: raise HTTPException(413,"Image must be under 8 MB")
    try: return detector.analyze(raw)
    except UnidentifiedImageError: raise HTTPException(415,"Upload a JPG or PNG image")
    except Exception as e: raise HTTPException(503,f"AI detection unavailable: {e}")

@app.post("/api/route")
def route(t:Trip):
    a,b=nearest(*t.start),nearest(*t.end); inc=by_edge(t.avoid_works)
    if a==b: raise HTTPException(400,"Start and destination are the same point")
    if not inc:
        n=path(a,b,t.vehicle,'fastest',inc)
        if not n: raise HTTPException(404,"No open route found")
        route_info=describe(n,t.vehicle,inc)
        return dict.fromkeys(PROFILES,route_info)
    out={}
    normal=by_edge(False) if t.avoid_works else inc
    for p in PROFILES:
        if not normal and p!='fastest':
            if 'fastest' in out:out[p]=out['fastest']
            continue
        n=path(a,b,t.vehicle,p,inc)
        if not n:continue
        info=describe(n,t.vehicle,inc)
        if t.avoid_works:
            baseline=path(a,b,t.vehicle,p,normal)
            if baseline and baseline!=n:
                before=describe(baseline,t.vehicle,inc)
                info['comparison']={'nodes':baseline,'segments':before['segments'],'min':before['min'],'construction':before['construction']}
        out[p]=info
    if not out: raise HTTPException(404,"No open route found")
    return out

@app.post("/api/reroute")
def reroute(r:Reroute):
    inc=by_edge(r.avoid_works); es=list(zip(r.remaining,r.remaining[1:]))
    if not all(G.has_edge(*e) for e in es): raise HTTPException(400,"Invalid route")
    j=next((k for k,e in enumerate(es) if blocking(inc.get(e,[]))),None)
    if j is None:
        if not r.avoid_works:return {"affected":False}
        j=next((k for k,e in enumerate(es) if any(x['type']=='construction' for x in inc.get(e,()))),None)
        if j is None:return {"affected":False}
        n=path(r.remaining[0],r.remaining[-1],r.vehicle,r.profile,inc)
        if not n or n==r.remaining:return {"affected":False,"nearby":True}
        new,old=describe(n,r.vehicle,inc),describe(r.remaining,r.vehicle,inc)
        return dict(affected=True,works=True,route=new,reason="Mapped roadworks",ahead_km=round(sum(G[u][v]["length"] for u,v in es[:j])/1000,2),extra_min=round(new["min"]-old["min"],1))
    why=next(i for i in inc[es[j]] if blocking([i]))
    res={"affected":True,"ahead_km":round(sum(G[u][v]["length"] for u,v in es[:j])/1000,2),
         "reason":why["description"] or "Road closed","simulated":bool(why["simulated"]),"route":None}
    # When already following a route, explicitly avoid reported blocks on it.
    avoid={edge:[dict(item,verified=True) if blocking([item]) else item for item in items]
           for edge,items in inc.items()}
    n=path(r.remaining[0],r.remaining[-1],r.vehicle,r.profile,avoid)
    if not n:
        n=path(r.remaining[0],r.remaining[-1],r.vehicle,r.profile,inc)
    res["confirmed"]=why["verified"]
    if n and es[j] not in zip(n,n[1:]):
        new,old=describe(n,r.vehicle,inc),describe(r.remaining,r.vehicle,inc)
        k=next((k for k,(x,y) in enumerate(zip(n,r.remaining)) if x!=y),1)
        d=G.nodes[n[max(k-1,0)]]
        res.update(route=new,extra_min=round(new["min"]-old["min"],1),extra_km=round(new["km"]-old["km"],2),divert_at=[d["lat"],d["lon"]])
    return res

@app.get("/api/works")
def works():
    import gzip,json
    row=db.execute("SELECT data,updated FROM work_layer WHERE id=1").fetchone()
    if row:return {"updated":row["updated"],"roads":json.loads(row["data"])}
    with gzip.open(ROOT/"works.gz","rt",encoding="utf8") as f:
        return {"updated":None,"roads":json.load(f)}

@app.get("/api/incidents")
def list_incidents():
    evidence={}
    for row in db.execute('SELECT incident,url,publisher,published FROM evidence WHERE incident IS NOT NULL'):
        evidence.setdefault(row["incident"],[]).append(dict(row))
    return [{**i,"segment":G[i["u"]][i["v"]]["pts"] if G is not None and G.has_edge(i["u"],i["v"]) else None,
      "evidence":evidence.get(i["id"],[])} for i in incidents()]

last_refresh=0
@app.post("/api/refresh")
def refresh():
    global last_refresh
    if not app.state.sched or time.time()-last_refresh<120: raise HTTPException(429,"Refresh was run recently")
    last_refresh=time.time()
    for n in collector.JOBS: app.state.sched.modify_job(n,next_run_time=datetime.now())
    return {"ok":True}

@app.get("/api/dashboard")
def dashboard():
    one=lambda q:db.execute(q).fetchone()[0]; a=incidents()
    return {"sources":[dict(r) for r in db.execute("SELECT * FROM sources")],
      "automatic":sum(i["source"]!="community" for i in a),"manual":sum(i["source"]=="community" and not i["simulated"] for i in a),
      "construction":sum(i["type"]=="construction" for i in a),"closures":sum(i["type"]=="closure" and i["verified"] for i in a),
      "unverified":sum(not i["verified"] for i in a),
      "duplicates":one("SELECT COUNT(incident)-COUNT(DISTINCT incident) FROM evidence"),
      "unlocated":[dict(r) for r in db.execute("SELECT url,title,publisher FROM evidence WHERE incident IS NULL ORDER BY published DESC LIMIT 15")]}

@app.post("/api/incidents")
async def report(r:Report,req:Request):
    limit(req)
    if r.type not in TYPES: raise HTTPException(422,"Unknown incident type")
    if r.u is not None and G.has_edge(r.u,r.v):
        u,v=r.u,r.v
        if not r.simulated:
            pts=G[u][v]['pts']
            def distance(a,b):
                dx,dy=b[0]-a[0],b[1]-a[1]
                x,y=r.lat-a[0],r.lon-a[1]
                t=max(0,min(1,(dx*x+dy*y)/(dx*dx+dy*dy or 1)))
                return math.hypot(x-t*dx,y-t*dy)
            if min(distance(a,b) for a,b in zip(pts,pts[1:]))>.0001:
                raise HTTPException(400,"Select a point on the intended road.")
    else:
        e=spatial.near(G,r.lat,r.lon,.00055)
        if not e: raise HTTPException(400,"No mapped road near that point")
        u,v=e[1:]
    old=next((i for i in incidents() if i["simulated"]==r.simulated and not i["outdated"] and i["type"]==r.type and {i["u"],i["v"]}=={u,v}),None)
    if old:
        ident=old["id"]
        if not db.execute("SELECT 1 FROM votes WHERE incident=? AND user=?",(ident,r.user)).fetchone():
            db.execute("INSERT INTO votes VALUES(?,?,'confirm')",(ident,r.user))
    else:
        ident=db.execute("INSERT INTO incidents(type,u,v,lat,lon,description,simulated,created) VALUES(?,?,?,?,?,?,?,?)",
            (r.type,u,v,r.lat,r.lon,r.description,r.simulated,time.time())).lastrowid
        db.execute("INSERT INTO votes VALUES(?,?,'report')",(ident,r.user))
    db.commit(); await broadcast("changed"); return {"id":ident,"u":u,"v":v}

@app.post("/api/incidents/{ident}/vote")
async def vote(ident:int,x:Vote,req:Request):
    limit(req)
    if not db.execute("SELECT 1 FROM incidents WHERE id=? AND status='active'",(ident,)).fetchone(): raise HTTPException(404,"Not found")
    mine=db.execute("SELECT kind FROM votes WHERE incident=? AND user=?",(ident,x.user)).fetchall()
    if x.kind!="reopen" and mine: raise HTTPException(409,"You already reported or voted")
    db.execute("INSERT OR IGNORE INTO votes VALUES(?,?,?)",(ident,x.user,x.kind))
    db.execute("UPDATE incidents SET verified_at=? WHERE id=?",(time.time(),ident))
    n=db.execute("SELECT COUNT(*) FROM votes WHERE incident=? AND kind='reopen'",(ident,)).fetchone()[0]
    if n>=2: db.execute("UPDATE incidents SET status='resolved' WHERE id=?",(ident,))
    db.commit(); await broadcast("reopened" if n>=2 else "changed"); return {"reopen_votes":n}

@app.post("/api/demo/reset")
async def reset():
    db.execute("DELETE FROM votes WHERE incident IN (SELECT id FROM incidents WHERE simulated=1)")
    db.execute("DELETE FROM incidents WHERE simulated=1"); db.commit(); await broadcast("changed"); return {"ok":True}

@app.websocket("/ws")
async def ws(s:WebSocket):
    await s.accept(); clients.add(s)
    try:
        while True: await s.receive_text()
    except WebSocketDisconnect: clients.discard(s)
