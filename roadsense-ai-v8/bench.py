"""Times routing on a generated 120x120 grid (not the real Chennai map)."""
import os,tempfile,time,math; os.environ["ROADSENSE_DB"]=tempfile.mktemp()
import networkx as nx, app, spatial
G=nx.DiGraph(); N=120
for i in range(N):
    for j in range(N): G.add_node(i*N+j,lat=12.8+i*.002,lon=80.1+j*.0015)
for i in range(N):
    for j in range(N):
        for a,b in ((i+1,j),(i,j+1)):
            if a<N and b<N:
                for u,v in ((i*N+j,a*N+b),(a*N+b,i*N+j)):
                    G.add_edge(u,v,time=20,length=200,hw="primary",name="",pts=[[G.nodes[x]["lat"],G.nodes[x]["lon"]] for x in (u,v)])
app.G=G
def t(label,f):
    s=time.perf_counter(); f(); print(f"{label}: {(time.perf_counter()-s)*1000:.0f} ms")
print(G.number_of_nodes(),"nodes",G.number_of_edges(),"edges")
t("build index (once, at startup)",lambda:spatial.index(G))
t("OLD snap, scans every node",lambda:min(G.nodes,key=lambda n:math.hypot(G.nodes[n]["lat"]-12.9,G.nodes[n]["lon"]-80.18)))
t("NEW snap",lambda:app.nearest(12.9,80.18))
old=lambda:min((min(math.hypot(y-12.9,x-80.18) for y,x in d["pts"]),u,v) for u,v,d in G.edges(data=True))
t("OLD road match, scans every edge",old)
t("NEW road match",lambda:spatial.near(G,12.9,80.18,.003))
for e in ((12.81,80.11,13.03,80.27),(12.85,80.2,12.9,80.22)):
    t("full 3-route request",lambda:app.route(app.Trip(start=e[:2],end=e[2:])))
