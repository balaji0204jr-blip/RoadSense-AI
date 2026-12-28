import threading, time, uvicorn, app
def serve():
    s=uvicorn.Server(uvicorn.Config(app.app,port=8765,log_level="error")); threading.Thread(target=s.run,daemon=True).start()
    while not s.started: time.sleep(.05)
