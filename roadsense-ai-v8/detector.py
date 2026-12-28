"""Pretrained RDD2022 road-damage model (oracl4/RoadDamageDetection), CPU only."""
import base64, hashlib, io, urllib.request
from pathlib import Path
from PIL import Image, ImageOps

URL="https://raw.githubusercontent.com/oracl4/RoadDamageDetection/c0e8b7c35b22f27273ef8625111a7cd63e3c9359/models/YOLOv8_Small_RDD.pt"
SHA="7f2ceb8f6f3dfcc8fffd98cb488281be725150aed0f06cf21c4db72b5cd0a62b"
PATH=Path(__file__).parent/"weights"/"rdd.pt"
model=None

def ensure():
    ok=lambda b:hashlib.sha256(b).hexdigest()==SHA
    if PATH.exists() and ok(PATH.read_bytes()): return
    data=urllib.request.urlopen(URL,timeout=120).read()
    if not ok(data): raise RuntimeError("Model checksum mismatch")
    PATH.parent.mkdir(exist_ok=True); PATH.write_bytes(data)

def analyze(raw):
    global model
    img=Image.open(io.BytesIO(raw)); img=ImageOps.exif_transpose(img).convert("RGB")
    if model is None:
        from ultralytics import YOLO
        ensure()
        model=YOLO(str(PATH))
    r=model.predict(img,conf=0.25,device="cpu",verbose=False)[0]
    found=[{"type":r.names[int(b.cls)],"confidence":round(float(b.conf)*100),
            "box":[round(x) for x in b.xyxy[0].tolist()]} for b in r.boxes]
    # Rule of thumb from box area in the photo, not physical size or depth
    area=min(1,sum((d["box"][2]-d["box"][0])*(d["box"][3]-d["box"][1]) for d in found)/(img.width*img.height))
    severity=None if not found else "Critical" if area>=.25 else "High" if area>=.1 else "Moderate" if area>=.03 else "Low"
    score=None if not found else max(0,round(90-150*area-5*len(found)))
    out=Image.fromarray(r.plot()[...,::-1]); out.thumbnail((900,900)); buf=io.BytesIO(); out.save(buf,"JPEG")
    return {"detections":found,"severity":severity,"score":score,"image":base64.b64encode(buf.getvalue()).decode()}
