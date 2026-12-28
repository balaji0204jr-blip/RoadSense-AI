"""Persistent storage and automatic collection (Google News RSS, OSM Overpass)."""
import os, re, math, time, shutil, sqlite3, threading
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
import httpx, spatial, json, calendar
from urllib.parse import urlparse

HOME=Path(os.getenv("LOCALAPPDATA") or Path.home())/"RoadSenseAI"
DB_PATH=os.getenv("ROADSENSE_DB") or str(HOME/"roadsense.db")
UA={"User-Agent":"RoadSenseAI-hackathon/1.0 (local prototype)"}
BBOX="12.68,80.015,13.135,80.325"
lock=threading.Lock()

def connect():
    if not os.getenv("ROADSENSE_DB"):
        HOME.mkdir(parents=True,exist_ok=True); old=Path(__file__).parent/"roadsense.db"
        if old.exists() and not Path(DB_PATH).exists(): shutil.copy(old,DB_PATH)
    db=sqlite3.connect(DB_PATH,check_same_thread=False,timeout=30); db.row_factory=sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY, type TEXT, u INT, v INT, lat REAL, lon REAL,
 description TEXT, simulated INT, status TEXT DEFAULT 'active', created REAL);
CREATE TABLE IF NOT EXISTS votes(incident INT, user TEXT, kind TEXT, UNIQUE(incident,user,kind));
CREATE TABLE IF NOT EXISTS evidence(url TEXT PRIMARY KEY, incident INT, publisher TEXT, title TEXT, published REAL);
CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY, last_ok REAL, error TEXT);
CREATE TABLE IF NOT EXISTS work_layer(id INTEGER PRIMARY KEY, data TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS places(name TEXT PRIMARY KEY, lat REAL, lon REAL);
""")
    have={r[1] for r in db.execute("PRAGMA table_info(incidents)")}
    for col in ("source TEXT DEFAULT 'community'","base INT DEFAULT 30","verified_at REAL","expected TEXT"):
        if col.split()[0] not in have: db.execute("ALTER TABLE incidents ADD COLUMN "+col)
    db.commit(); return db

KEYWORDS=[("diversion",r"diver(sion|ted)|போக்குவரத்து மாற்றம்"),
 ("closure",r"road (is |to be )?(closed|blocked|closure)|closed (to|for) (traffic|vehicles)|சாலை மூடல்"),
 ("waterlogging",r"water ?logg|inundat|flooded|தண்ணீர் தேங்க"),
 ("pothole",r"pothole|பள்ளம்|குண்டும் குழியும்"),
 ("construction",r"metro (work|construction)|drain\w* work|excavat|flyover|pipeline|resurfac|road work|road construction|சாலைப் பணி|மெட்ரோ பணி|வடிகால் பணி")]
LOCALITIES={"adyar":"அடையாறு","velachery":"வேளச்சேரி","guindy":"கிண்டி","t. nagar":"தி.நகர்","anna nagar":"அண்ணா நகர்",
 "tambaram":"தாம்பரம்","koyambedu":"கோயம்பேடு","sholinganallur":"சோழிங்கநல்லூர்","kelambakkam":"கேளம்பாக்கம்",
 "thiruporur":"திருப்போரூர்","perungudi":"பெருங்குடி","porur":"போரூர்","mylapore":"மயிலாப்பூர்","saidapet":"சைதாப்பேட்டை",
 "thoraipakkam":"துரைப்பாக்கம்","medavakkam":"மேடவாக்கம்","nungambakkam":"நுங்கம்பாக்கம்","vadapalani":"வடபழனி"}
ALIASES={"omr":"rajiv gandhi salai","ஓஎம்ஆர்":"rajiv gandhi salai","gst road":"grand southern trunk","ecr":"east coast road","அண்ணா சாலை":"anna salai"}

def extract(title,roads):
    """Rule-based NLP: (type, road, locality, expected date). Missing parts are None."""
    t=title.lower()
    for a,b in ALIASES.items(): t=re.sub(rf"(?<!\w){a}(?!\w)",b,t)
    kind=next((k for k,p in KEYWORDS if re.search(p,t)),None)
    road=max((r for r in roads if len(r)>=8 and r in t),key=len,default=None)
    rest=t.replace(road," ") if road else t
    place=next((p for p,ta in LOCALITIES.items() if re.search(rf"(?<!\w){re.escape(p)}(?!\w)",rest) or ta in rest),None)
    until=re.search(r"(?:till|until) (\d{1,2} [a-z]+|[a-z]+ \d{1,2})",t)
    return kind,road,place,until and until[1]

def geocode(db,name):
    row=db.execute("SELECT lat,lon FROM places WHERE name=?",(name,)).fetchone()
    if row: return tuple(row)
    import local_search
    choices=local_search.lookup(name)
    if choices and local_search.norm(choices[0]['name'])==local_search.norm(name):
        return choices[0]['lat'],choices[0]['lon']
    import search
    found=search.nominatim(name+", Chennai")
    if not found:return None
    p=(found[0]["lat"],found[0]["lon"])
    db.execute("INSERT OR REPLACE INTO places VALUES(?,?,?)",(name,*p)); db.commit();return p
def dist(a,b): return math.hypot(a[0]-b[0],(a[1]-b[1])*math.cos(math.radians(a[0])))

def locate(db,G,road,place):
    """Map only when both a road and a locality are named and they are within ~1.5 km."""
    if not (road and place): return None
    p=geocode(db,place)
    if not p: return None
    if not hasattr(G,'road_names'):
        G.road_names={}
        for u,v,d in G.edges(data=True):
            for n in d.get("name","").split("|"):
                if n:G.road_names.setdefault(n,[]).append((u,v,d['pts']))
    edges=[(dist(q,p),u,v,q) for u,v,points in G.road_names.get(road,()) for q in points]
    best=min(edges,default=None)
    return (best[1],best[2],*best[3]) if best and best[0]<.0135 else None

def add(db,kind,spot,url,publisher,title,published,source,base,expected=None):
    if db.execute("SELECT 1 FROM evidence WHERE url=?",(url,)).fetchone(): return
    ident=None
    if spot:
        u,v,lat,lon=spot
        where="source!='community' AND type=? AND status='active' AND "
        old=db.execute("SELECT id FROM incidents WHERE "+where+("u=? AND v=?" if u else "lat=? AND lon=?"),(kind,u,v) if u else (kind,lat,lon)).fetchone()
        if old:
            ident=old[0]
            pubs={r[0] for r in db.execute("SELECT publisher FROM evidence WHERE incident=?",(ident,))}
            if source=="official": db.execute("UPDATE incidents SET base=90,source='official',created=? WHERE id=?",(published,ident))
            elif publisher not in pubs: db.execute("UPDATE incidents SET base=MAX(base,50) WHERE id=?",(ident,))
        else:
            ident=db.execute("INSERT INTO incidents(type,u,v,lat,lon,description,simulated,created,source,base,expected) VALUES(?,?,?,?,?,?,0,?,?,?,?)",
              (kind,u,v,lat,lon,title[:300],published,source,base,expected)).lastrowid
    db.execute("INSERT INTO evidence VALUES(?,?,?,?,?)",(url,ident,publisher,title,published))

def news(db,G):
    roads={n for _,_,d in G.edges(data=True) for n in d.get("name","").split("|") if n}
    queries=[("en-IN","IN:en",'Chennai ("road closed" OR "traffic diversion" OR pothole OR waterlogging OR "metro work" OR "drain work") when:30d'),
             ("ta","IN:ta","சென்னை (சாலை OR போக்குவரத்து மாற்றம்) when:30d")]
    for hl,ceid,q in queries:
        r=httpx.get("https://news.google.com/rss/search",params={"q":q,"hl":hl,"gl":"IN","ceid":ceid},headers=UA,timeout=30,follow_redirects=True).raise_for_status()
        for item in ET.fromstring(r.content).iter("item"):
            title,url=item.findtext("title",""),item.findtext("link","")
            kind,road,place,until=extract(title,roads)
            if not kind or not url: continue
            if db.execute('SELECT 1 FROM evidence WHERE url=?',(url,)).fetchone():continue
            when=parsedate_to_datetime(item.findtext("pubDate")).timestamp()
            add(db,kind,locate(db,G,road,place),url,item.findtext("source","unknown"),title,when,"news",30,until)
            db.commit()

def osm(db,G):
    q=f'[out:json][timeout:60];way["highway"="construction"]({BBOX});out meta geom;'
    j=httpx.get("https://overpass.kumi.systems/api/interpreter",params={"data":q},headers=UA,timeout=90).raise_for_status().json()
    if j.get("remark"): raise ValueError(j["remark"])
    rows=[]
    for e in j["elements"]:
        pts=[[p["lat"],p["lon"]] for p in e["geometry"]]
        edited=calendar.timegm(time.strptime(e["timestamp"],"%Y-%m-%dT%H:%M:%SZ"))
        if len(pts)>1:rows.append([e["id"],e.get("tags",{}).get("name",""),edited,pts])
    db.execute("INSERT OR REPLACE INTO work_layer VALUES(1,?,?)",(json.dumps(rows),time.time()))
    db.execute("UPDATE incidents SET status='resolved' WHERE source='map' AND type='construction'")
    db.commit()

JOBS={"Google News RSS":(news,15),"OpenStreetMap Overpass":(osm,360)}

def run(name,G):
    with lock:
        db=connect()
        try:
            JOBS[name][0](db,G)
            db.execute("INSERT OR REPLACE INTO sources VALUES(?,?,NULL)",(name,time.time()))
        except Exception as e:
            db.rollback()
            db.execute("INSERT INTO sources VALUES(?,NULL,?) ON CONFLICT(name) DO UPDATE SET error=excluded.error",(name,str(e)[:200]))
        db.commit(); db.close()
