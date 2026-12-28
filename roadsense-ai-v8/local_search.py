"""In-memory SQLite FTS5 index over the bundled Chennai OSM extracts."""
import sqlite3, re, gzip, json, threading
from pathlib import Path
root=Path(__file__).resolve().parent
lock=threading.Lock()
db=sqlite3.connect(':memory:',check_same_thread=False)
def norm(s):
    return ' '.join(re.sub(r'[^a-z0-9\u0b80-\u0bff]+',' ',s.lower()).split())
def rows():
    with gzip.open(root/'places.gz','rt',encoding='utf8') as f:
        for n,d,a,x,y in json.load(f):
            yield norm(n),norm(a),norm(d),n,d,x,y
    with gzip.open(root/'streets.gz','rt',encoding='utf8') as f:
        for n,x,y in json.load(f):
            yield norm(n),'','street',n,'Street · approximate point',x,y
db.execute('CREATE VIRTUAL TABLE poi USING fts5(title,aliases,details,name UNINDEXED,description UNINDEXED,lat UNINDEXED,lon UNINDEXED)')
db.executemany('INSERT INTO poi VALUES(?,?,?,?,?,?,?)',rows())
db.commit()
def lookup(s):
    q=norm(s)
    if q.endswith(' chennai'):q=q[:-8].strip()
    if not q or q.isdigit():return []
    terms=q.split()
    with lock:
        result=db.execute("""SELECT name,description,lat,lon FROM poi WHERE poi MATCH ?
            ORDER BY CASE WHEN details LIKE 'university%' AND instr(aliases,?)>0 THEN -1
            WHEN title=? THEN 0 WHEN title LIKE ? THEN 1 WHEN aliases=? THEN 2 ELSE 3 END,
            CASE WHEN details LIKE 'college%' OR details LIKE 'university%' OR details LIKE 'aerodrome%' THEN 0 WHEN details IN ('suburb','town','village','neighbourhood','city','quarter','locality') THEN 0 ELSE 1 END,
            bm25(poi,6,4,1),length(title) LIMIT 20""",
            (' '.join('"'+w+'"*' for w in terms),q,q,q+'%',q)).fetchall()
    out=[];seen=set()
    for n,d,x,y in result:
        key=(n,round(x,3),round(y,3))
        if key in seen:continue
        seen.add(key)
        out.append(dict(name=n,address=d+' · Chennai area, OSM',lat=x,lon=y))
    return out[:8]
