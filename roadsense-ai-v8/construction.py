"""Map orange OSM ways to nearby drivable edges. Proximity is not proof of closure."""
import math, threading
import spatial
lock=threading.Lock()

def overlay(graph,source,stamp):
    with lock:
        cached=getattr(graph,'work_cache',None)
        if cached and cached[0]==stamp:return cached[1]
        cells=spatial.index(graph)
        result={}
        for way,name,edited,points in source()['roads']:
            matched=set()
            for a,b in zip(points,points[1:]):
                count=max(1,math.ceil(math.dist(a,b)*111320/6))
                for t in range(count+1):
                    x,y=(p+(q-p)*t/count for p,q in zip(a,b))
                    row,col=int(x*500),int(y*500)
                    for h in range(row-1,row+2):
                        for j in range(col-1,col+2):
                            for u,v,pts in cells.get((h,j),()):
                                if (u,v) in matched: continue
                                for l,r in zip(pts,pts[1:]):
                                    dx,dy=(r[0]-l[0])*111320,(r[1]-l[1])*108500
                                    px,py=(x-l[0])*111320,(y-l[1])*108500
                                    z=max(0,min(1,(px*dx+py*dy)/(dx*dx+dy*dy or 1)))
                                    if (px-z*dx)**2+(py-z*dy)**2<=12**2:
                                        matched.add((u,v))
                                        if graph.has_edge(v,u):matched.add((v,u))
                                        break
            item=dict(id='osm-'+str(way),type='construction',description=name or 'Mapped construction',
                      state='mapped',simulated=False,verified=False,created=edited,confidence=0)
            for edge in matched:result.setdefault(edge,[]).append(item)
        graph.work_cache=stamp,result
        return result
