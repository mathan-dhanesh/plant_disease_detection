"""
LeafScout - Final Backend (Colab + ngrok)
------------------------------------------------------------------------
Idha ORU fresh Colab cell la NERAVA copy-paste pannitu run pannunga.

PREREQUISITE (Drive la upload pannirukanum):
    /content/drive/MyDrive/leafscout.html
    /content/drive/MyDrive/manifest.json       (optional, PWA install ku)
    /content/drive/MyDrive/service-worker.js   (optional, PWA install ku)
"""

!pip install fastapi uvicorn python-multipart pyngrok nest-asyncio ultralytics --quiet

import io
import os
import nest_asyncio
import uvicorn
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse, FileResponse
from PIL import Image
from ultralytics import YOLO
from pyngrok import ngrok

nest_asyncio.apply()

# ---- Paths (Drive) ----
MODEL_PATH = "/content/drive/MyDrive/Plant_Disease_Project_Results/checkpoints/best.pt"
HTML_PATH = "/content/drive/MyDrive/leafscout.html"
MANIFEST_PATH = "/content/drive/MyDrive/manifest.json"
SW_PATH = "/content/drive/MyDrive/service-worker.js"

CONF_THRESHOLD = 0.35

print("Loading model...")
model = YOLO(MODEL_PATH)
print("Model loaded!")

app = FastAPI(title="LeafScout API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=HTMLResponse)
def home():
    with open(HTML_PATH, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/manifest.json")
def manifest():
    if os.path.exists(MANIFEST_PATH):
        return FileResponse(MANIFEST_PATH, media_type="application/json")
    return JSONResponse({"error": "manifest not found"})


@app.get("/service-worker.js")
def service_worker():
    if os.path.exists(SW_PATH):
        return FileResponse(SW_PATH, media_type="application/javascript")
    return JSONResponse({"error": "service worker not found"})


@app.get("/classes")
def get_classes():
    return {"classes": list(model.names.values())}


@app.post("/predict")
async def predict(file: UploadFile = File(...)):
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file must be an image")

    contents = await file.read()
    try:
        image = Image.open(io.BytesIO(contents)).convert("RGB")
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read image file")

    results = model.predict(image, conf=CONF_THRESHOLD, verbose=False)
    result = results[0]

    detections = []
    for box in result.boxes:
        cls_id = int(box.cls[0])
        conf = float(box.conf[0])
        x1, y1, x2, y2 = box.xyxy[0].tolist()
        detections.append({
            "class_id": cls_id,
            "class_name": model.names[cls_id],
            "confidence": round(conf, 4),
            "bbox": {"x1": round(x1, 2), "y1": round(y1, 2), "x2": round(x2, 2), "y2": round(y2, 2)}
        })

    return JSONResponse(content={
        "filename": file.filename,
        "image_width": image.width,
        "image_height": image.height,
        "detections_count": len(detections),
        "detections": detections,
    })


# ---- Free up port 8000 if a previous run is still holding it ----
os.system("fuser -k 8000/tcp")

# ---- ngrok tunnel ----
NGROK_AUTHTOKEN = "PASTE_YOUR_NGROK_TOKEN_HERE"
ngrok.set_auth_token(NGROK_AUTHTOKEN)
ngrok.kill()

public_url = ngrok.connect(8000)
print(f"\nOpen this in your browser (NOT a local file): {public_url}\n")

config = uvicorn.Config(app, host="0.0.0.0", port=8000)
server = uvicorn.Server(config)
await server.serve()
