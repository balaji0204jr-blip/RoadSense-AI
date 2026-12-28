"""Run while the app is running: prints the top live result for each test query."""
import httpx, time
for q in ["SSN College of Engineering","Thiruporur","Kelambakkam","T Nagar","Chennai Central Railway Station","Phoenix Marketcity Chennai",
 "Marina Beach","Sholinganallur","Velachery","Anna Nagar Tower Park","Chennai International Airport","600017","IIT Madras","SRM University Kattankulathur"]:
    r=httpx.get("http://127.0.0.1:8000/api/search",params={"q":q,"submit":0},trust_env=False,timeout=30); j=r.json()
    print(q,f"[{r.elapsed.total_seconds()*1000:.0f} ms]","->",(f"{j[0]['address']} ({j[0]['lat']:.4f},{j[0]['lon']:.4f})" if j else "NO RESULTS") if r.is_success else j["detail"]); time.sleep(1)
for a,b in [("SSN College of Engineering","T Nagar"),("Kelambakkam","Sholinganallur"),("Velachery","Guindy"),("Marina Beach","Anna Nagar")]:
    s,e=[httpx.get("http://127.0.0.1:8000/api/search",params={"q":q,"submit":1},trust_env=False,timeout=30).json() for q in (a,b)]
    if not (isinstance(s,list) and s and isinstance(e,list) and e): print(a,"->",b,"search failed"); continue
    r=httpx.post("http://127.0.0.1:8000/api/route",json={"start":[s[0]["lat"],s[0]["lon"]],"end":[e[0]["lat"],e[0]["lon"]]},trust_env=False,timeout=60)
    print(a,"->",b,f"route {r.elapsed.total_seconds():.2f} s, status {r.status_code}")
