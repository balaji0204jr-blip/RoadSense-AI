"""Browser test on a tiny test road network with a stubbed geocoder (no internet needed)."""
import threading, time, uvicorn
import test_app, app, search
from playwright.sync_api import sync_playwright, expect
P={"Alpha":(13,80.20),"Omega":(13,80.23)}
search.search=lambda q,s:[{"name":n,"address":"TEST","lat":a,"lon":b} for n,(a,b) in P.items() if n.lower().startswith(q.lower())]
def serve():
    s=uvicorn.Server(uvicorn.Config(app.app,port=8765,log_level="error")); threading.Thread(target=s.run,daemon=True).start()
    while not s.started: time.sleep(.05)
serve()
with sync_playwright() as p:
    pg=p.chromium.launch(executable_path=__import__('os').getenv('TEST_CHROME')).new_page(); errors=[]; pg.on("pageerror",lambda e:errors.append(str(e)))
    pg.route("**/*openstreetmap.org/**",lambda r:r.abort())
    pg.goto("http://127.0.0.1:8765")
    for box,name in [("#from","Alpha"),("#to","Omega")]:
        pg.locator(box).press_sequentially(name[:3]); pg.locator(".sug",has_text=name).click()
    pg.click("#go"); expect(pg.locator("#cards")).to_contain_text("3 min")
    pg.click("#pick"); assert pg.evaluate("picking")==1
    pg.reload(); pg.locator("#from").click(); expect(pg.locator(".sug").first).to_be_visible()
    assert not errors,errors; print("BROWSER TEST PASSED")
