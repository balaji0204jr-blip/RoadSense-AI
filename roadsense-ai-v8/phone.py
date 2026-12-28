"""Private phone launcher. One QR link per server process."""
import os, json, subprocess, secrets, shutil, time, threading, socket, re
from pathlib import Path
from http.cookies import SimpleCookie
import qrcode, uvicorn
from starlette.responses import HTMLResponse, PlainTextResponse, Response
from starlette.requests import Request

class Pair:
    def __init__(self,app,origin):
        self.app=app
        self.origin=origin
        self.key=secrets.token_urlsafe(32)
        self.cookie=secrets.token_urlsafe(32)

    async def __call__(self,scope,receive,send):
        if scope['type']=='lifespan':return await self.app(scope,receive,send)
        headers=dict(scope['headers'])
        cookies=SimpleCookie()
        cookies.load(headers.get(b'cookie',b'').decode('latin1'))
        valid='rs_session' in cookies and cookies['rs_session'].value==self.cookie
        origin=headers.get(b'origin',b'').decode('latin1')
        if scope['type']=='websocket':
            if not valid or origin!=self.origin:return await send({'type':'websocket.close','code':1008})
            return await self.app(scope,receive,send)
        if scope['path']=='/pair' and scope['method']=='GET':
            resp=HTMLResponse("""<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
            <body style="background:#102038;color:white;font:18px system-ui;padding:24px">
            <h2>RoadSense</h2><p id="state">Connecting to your laptop…</p>
            <script>
            const key=location.hash.slice(1);history.replaceState(null,'','/pair');
            fetch('/pair',{method:'POST',body:key}).then(r=>{
             if(r.ok)location.replace('/');else document.querySelector('#state').textContent='Scan the latest QR code on your laptop.'
            }).catch(()=>document.querySelector('#state').textContent='Connection failed. Check Tailscale and scan again.');
            </script>""",headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
        elif scope['method']!='GET' and origin!=self.origin:
            resp=PlainTextResponse('Origin mismatch',403)
        elif scope['path']=='/pair' and scope['method']=='POST':
            req=Request(scope,receive)
            if await req.body()==self.key.encode():
                resp=Response(status_code=204)
                resp.set_cookie('rs_session',self.cookie,secure=True,httponly=True,samesite='strict')
            else:resp=Response(status_code=403)
        elif valid:return await self.app(scope,receive,send)
        else:resp=PlainTextResponse('Scan the current RoadSense QR code on your laptop.',401)
        return await resp(scope,receive,send)

def main():
    cli=shutil.which('tailscale') or str(Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Tailscale/tailscale.exe')
    if not Path(cli).is_file():raise SystemExit('Install Tailscale from https://tailscale.com/download on this laptop and phone first.')
    status=json.loads(subprocess.check_output([cli,'status','--json']))
    host=status['Self']['DNSName'].rstrip('.')
    if status.get('BackendState')!='Running' or not re.fullmatch('[a-zA-Z0-9.-]+',host):
        raise SystemExit('Sign in to Tailscale and connect first.')
    origin='https://'+host+':8443'
    from app import app
    gate=Pair(app,origin)
    server=uvicorn.Server(uvicorn.Config(gate,host='127.0.0.1',port=8137,access_log=False))
    worker=threading.Thread(target=server.run,daemon=True)
    worker.start()
    while not server.started:
        if not worker.is_alive():raise SystemExit('Cannot start server. Close any other phone launcher.')
        time.sleep(.2)
    print('If Tailscale asks to enable Serve, follow its link. Keep this window open.')
    proc=subprocess.Popen([cli,'serve','--https=8443','http://127.0.0.1:8137'])
    try:
        time.sleep(2)
        if proc.poll() is None:
            url=origin+'/pair#'+gate.key
            print('Private pairing link for your own devices only. Wait for Tailscale Serve to be ready.\n'+url)
            qrcode.make(url).get_image().show(title='RoadSense • Scan with phone')
            proc.wait()
        if proc.returncode:raise SystemExit('Tailscale Serve could not start. Check the message above.')
    except KeyboardInterrupt:
        if proc.poll() is None:proc.terminate()
    finally:
        server.should_exit=True
        worker.join(timeout=3)
if __name__=='__main__':main()
