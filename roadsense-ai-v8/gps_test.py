import time, test_app, app
from e2e_server import serve
from playwright.sync_api import sync_playwright
serve()
with sync_playwright() as p:
    c=p.chromium.launch(executable_path=__import__('os').getenv('TEST_CHROME')).new_context(permissions=["geolocation"],geolocation={"latitude":13,"longitude":80.2,"accuracy":10})
    pg=c.new_page(); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e))); pg.route("**/*openstreetmap.org/**",lambda r:r.abort())
    pg.goto("http://127.0.0.1:8765")
    def go():
        pg.fill("#from","13,80.20"); pg.fill("#to","13,80.23"); pg.click("#go"); pg.wait_for_function("path&&path.nodes[0]===1")
    go(); pg.click("#live"); pg.wait_for_function("document.querySelector('#nav').textContent.includes('km')")
    t=time.time()
    for n in range(4): c.set_geolocation({"latitude":13.01,"longitude":80.22+n*1e-5,"accuracy":10}); pg.wait_for_timeout(150)
    pg.wait_for_function("path.nodes[0]===5"); print(f"missed turn: auto recalculated in {time.time()-t:.2f}s (includes fix spacing)")
    pg.click("#live"); go(); t=time.time()
    pg.request.post("http://127.0.0.1:8765/api/incidents",data={"type":"closure","lat":13,"lon":80.225,"u":3,"v":4,"user":"tester","simulated":True,"description":"TEST"})
    pg.wait_for_function("path.nodes.includes(5)"); print(f"closure: auto rerouted in {time.time()-t:.2f}s")
    assert not errs,errs
