import io
import os
import sys
import json
import requests as http_requests
from datetime import datetime, timedelta
from typing import Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import cv2
import numpy as np
from fastapi import FastAPI, File, UploadFile, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse, FileResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from PIL import Image
from ultralytics import YOLO
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel
import uvicorn

from database import init_db, get_db, DB_PATH

def load_env_file():
    for env_path in [os.path.join(BASE_DIR, ".env"), os.path.join(os.path.dirname(BASE_DIR), ".env")]:
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        os.environ[k.strip()] = v.strip().strip('"').strip("'")

load_env_file()

MODEL_PATH      = os.path.join(BASE_DIR, "checkpoints", "best.pt")
RICE_MODEL_PATH = os.path.join(BASE_DIR, "checkpoints", "rice_best.pt")
HTML_PATH       = os.path.join(BASE_DIR, "templates", "leafscout.html")
MANIFEST_PATH   = os.path.join(BASE_DIR, "static", "manifest.json")
SW_PATH         = os.path.join(BASE_DIR, "static", "service-worker.js")

CONF_THRESHOLD = 0.45

# Load OpenCV face detector for Out-Of-Distribution validation
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

def validate_input_image(pil_img: Image.Image):
    """
    Validates if the uploaded image is suitable for plant disease detection.
    Filters out human faces, flowcharts, diagrams, documents, and non-plant objects
    to prevent out-of-distribution false positives.
    """
    np_img = np.array(pil_img)
    if len(np_img.shape) == 2:
        np_img = cv2.cvtColor(np_img, cv2.COLOR_GRAY2RGB)
    elif np_img.shape[2] == 4:
        np_img = cv2.cvtColor(np_img, cv2.COLOR_RGBA2RGB)
    
    # 1. Human Face Detection Check
    gray = cv2.cvtColor(np_img, cv2.COLOR_RGB2GRAY)
    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(60, 60))
    if len(faces) > 0:
        return False, "FACE_DETECTED", "⚠️  (Human face detected. Please scan a plant leaf.)"
    
    # 2. Convert to HSV for Color & Saturation Analysis
    hsv = cv2.cvtColor(np_img, cv2.COLOR_RGB2HSV)
    h, s, v = cv2.split(hsv)
    total_pixels = np_img.shape[0] * np_img.shape[1]
    if total_pixels == 0:
        return False, "INVALID_IMAGE", "⚠️ தவறான படம். (Invalid image dimensions.)"
    
    # 3. Grayscale / Document / Low Saturation Check (Flowcharts, text documents, sketches)
    mean_saturation = float(np.mean(s))
    if mean_saturation < 18.0:
        saturated_pixels = int(np.count_nonzero(s > 35))
        if (saturated_pixels / float(total_pixels)) < 0.05:
            return False, "DIAGRAM_DETECTED", "⚠️ வரைபடம்/ஆவணம் (Diagram/Flowchart/Document) கண்டறியப்பட்டது. தயவுசெய்து உண்மையான பயிர் இலையை மட்டும் ஸ்கேன் செய்யவும். (Flowchart/Document detected. Please upload an actual plant leaf photo.)"

    # 4. White Canvas / Document Background Check (Flowcharts with high white background ratio)
    white_mask = (np_img[:, :, 0] > 235) & (np_img[:, :, 1] > 235) & (np_img[:, :, 2] > 235)
    white_ratio = float(np.count_nonzero(white_mask)) / float(total_pixels)

    # 5. Organic Plant / Vegetation Color Masks
    green_mask = cv2.inRange(hsv, np.array([25, 30, 25]), np.array([90, 255, 255]))
    yellow_brown_mask = cv2.inRange(hsv, np.array([10, 35, 30]), np.array([25, 255, 240]))
    
    plant_pixels = int(cv2.countNonZero(green_mask)) + int(cv2.countNonZero(yellow_brown_mask))
    plant_ratio = plant_pixels / float(total_pixels)

    # If the image has large white canvas (>60%) and low plant content (<18%), it's a flowchart or graphic
    if white_ratio > 0.60 and plant_ratio < 0.18:
        return False, "DIAGRAM_DETECTED", "⚠️ வரைபடம்/Flowchart போன்ற படம் கண்டறியப்பட்டது. பயிர் இலைப்பகுதியை மட்டும் படம் எடுத்து ஸ்கேன் செய்யவும். (Flowchart/Diagram detected. Please scan a real crop leaf.)"

    # 6. General Non-Plant / Insufficient Leaf Coverage Threshold
    if plant_ratio < 0.08:
        return False, "NON_PLANT_IMAGE", "⚠️ தாவர இலை எதுவும் படத்தில் தெளிவாகத் தெரியவில்லை. தயவுசெய்து பயிரின் இலைப்பகுதியை மட்டும் படம் எடுத்து ஸ்கேன் செய்யவும். (No plant leaf detected. Please take a clear photo of a plant leaf.)"
        
    return True, "VALID_PLANT", None

# ===========================
# JWT + Auth Config
# ===========================
SECRET_KEY   = os.environ.get("SECRET_KEY", "leafscout-super-secret-change-in-prod-2024")
ALGORITHM    = "HS256"
TOKEN_EXPIRE = 60 * 24 * 7   # 7 days in minutes

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

pwd_context   = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login", auto_error=False)

# ===========================
# Pydantic Models
# ===========================
class UserCreate(BaseModel):
    username: str
    password: str
    role: Optional[str] = "user"

class Token(BaseModel):
    access_token: str
    token_type: str
    username: str
    role: str = "user"

class AdminLoginRequest(BaseModel):
    username: str
    password: str

class ChatRequest(BaseModel):
    message: str
    context: Optional[str] = ""

# ===========================
# Auth Helper Functions
# ===========================
def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)

def create_access_token(data: dict) -> str:
    expire = datetime.utcnow() + timedelta(minutes=TOKEN_EXPIRE)
    to_encode = data.copy()
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user_payload(token: str = Depends(oauth2_scheme)) -> Optional[dict]:
    if not token:
        return None
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None

async def get_current_user(token: str = Depends(oauth2_scheme)) -> Optional[str]:
    payload = await get_current_user_payload(token)
    return payload.get("sub") if payload else None

async def get_current_admin(token: str = Depends(oauth2_scheme)) -> dict:
    if not token:
        raise HTTPException(status_code=401, detail="Admin authorization required. Please sign in as Admin.")
    payload = await get_current_user_payload(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid session or token expired.")
    username = payload.get("sub")
    db = get_db()
    user = db.cursor().execute("SELECT id, username, role FROM users WHERE username = ?", (username,)).fetchone()
    db.close()
    if not user or user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Forbidden: Admin privileges required.")
    return {"id": user["id"], "username": user["username"], "role": "admin"}

# ===========================
# Load YOLO Model
# ===========================
from contextlib import asynccontextmanager

os.environ.setdefault("YOLO_CONFIG_DIR", os.path.join("/tmp", "Ultralytics") if os.name != "nt" else os.path.join(BASE_DIR, ".ultralytics"))

model      = None
rice_model = None

def download_model_if_missing(dest_path: str, url: str, label: str):
    if os.path.exists(dest_path) or not url:
        return
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    print(f"Downloading {label} model from {url}...")
    try:
        with http_requests.get(url, stream=True, timeout=180) as r:
            r.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
        print(f"✅ Downloaded {label} model to {dest_path}")
    except Exception as err:
        print(f"❌ Failed to download {label} model: {err}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    global model, rice_model
    init_db()
    download_model_if_missing(MODEL_PATH, os.environ.get("MODEL_URL", "").strip(), "main")
    download_model_if_missing(RICE_MODEL_PATH, os.environ.get("RICE_MODEL_URL", "").strip(), "rice")
    if os.path.exists(MODEL_PATH):
        print("Loading main YOLO model...")
        model = YOLO(MODEL_PATH)
        print("✅ Main Model Loaded Successfully!")
    else:
        print(f"⚠️ Main model not found at {MODEL_PATH}. Upload best.pt or set MODEL_URL env var.")
    if os.path.exists(RICE_MODEL_PATH):
        print("Loading Rice YOLO model...")
        rice_model = YOLO(RICE_MODEL_PATH)
        print("✅ Rice Model Loaded Successfully!")
    else:
        print(f"ℹ️  Rice model not found at {RICE_MODEL_PATH}. Train it using rice_disease_train.ipynb.")
    yield

# ===========================
# FastAPI App
# ===========================
app = FastAPI(title="LeafScout API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ===========================
# Home Page
# ===========================
@app.get("/", response_class=HTMLResponse)
def home():
    with open(HTML_PATH, "r", encoding="utf-8") as file:
        return HTMLResponse(
            content=file.read(),
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )


# ===========================
# Manifest
# ===========================
@app.get("/manifest.json")
def manifest():
    if os.path.exists(MANIFEST_PATH):
        return FileResponse(MANIFEST_PATH, media_type="application/json")
    return JSONResponse({"error": "manifest.json not found"}, status_code=404)

# ===========================
# Service Worker
# ===========================
@app.get("/service-worker.js")
def service_worker():
    if os.path.exists(SW_PATH):
        return FileResponse(SW_PATH, media_type="application/javascript")
    return JSONResponse({"error": "service-worker.js not found"}, status_code=404)

# ===========================
# Authentication Endpoints
# ===========================
@app.post("/register")
def register(user: UserCreate):
    username = user.username.strip()
    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters.")
    if len(user.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
    if username.lower() == "admin":
        raise HTTPException(status_code=400, detail="The username 'admin' is reserved for administrators.")

    db = get_db()
    existing = db.cursor().execute(
        "SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (username,)
    ).fetchone()

    if existing:
        db.close()
        raise HTTPException(status_code=400, detail="Username already taken.")

    db.cursor().execute(
        "INSERT INTO users (username, hashed_password, role) VALUES (?, ?, 'user')",
        (username, hash_password(user.password))
    )
    db.commit()
    db.close()
    return {"message": "Account created successfully! You can now log in."}


@app.post("/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends()):
    db = get_db()
    user = db.cursor().execute(
        "SELECT * FROM users WHERE username = ?", (form.username.strip(),)
    ).fetchone()
    db.close()

    if not user or not verify_password(form.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    user_dict = dict(user)
    role = user_dict.get("role") or "user"
    token = create_access_token({"sub": user["username"], "user_id": user["id"], "role": role})
    return {"access_token": token, "token_type": "bearer", "username": user["username"], "role": role}


@app.post("/admin/login", response_model=Token)
def admin_login(form: OAuth2PasswordRequestForm = Depends()):
    db = get_db()
    user = db.cursor().execute(
        "SELECT * FROM users WHERE username = ?", (form.username.strip(),)
    ).fetchone()
    db.close()

    if not user or not verify_password(form.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Invalid admin username or password.")

    user_dict = dict(user)
    role = user_dict.get("role") or "user"
    if role != "admin":
        raise HTTPException(status_code=403, detail="Access denied: This account does not have Admin privileges.")

    token = create_access_token({"sub": user["username"], "user_id": user["id"], "role": "admin"})
    return {"access_token": token, "token_type": "bearer", "username": user["username"], "role": "admin"}


@app.post("/admin/login-json", response_model=Token)
def admin_login_json(req: AdminLoginRequest):
    db = get_db()
    user = db.cursor().execute(
        "SELECT * FROM users WHERE username = ?", (req.username.strip(),)
    ).fetchone()
    db.close()

    if not user or not verify_password(req.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Invalid admin username or password.")

    user_dict = dict(user)
    role = user_dict.get("role") or "user"
    if role != "admin":
        raise HTTPException(status_code=403, detail="Access denied: This account does not have Admin privileges.")

    token = create_access_token({"sub": user["username"], "user_id": user["id"], "role": "admin"})
    return {"access_token": token, "token_type": "bearer", "username": user["username"], "role": "admin"}


def parse_scan_row(r):
    dets = []
    try:
        dets = json.loads(r["detections_json"]) if r["detections_json"] else []
    except Exception:
        dets = []

    disease_names = []
    highest_conf = 0.0
    primary_treatment = {}
    has_disease = False

    for d in dets:
        nm = d.get("class_name", "")
        conf = float(d.get("confidence", 0.0))
        if conf > highest_conf:
            highest_conf = conf
            primary_treatment = d.get("treatment", {})
        if "healthy" in nm.lower():
            pass
        else:
            has_disease = True
        if nm and nm not in disease_names:
            disease_names.append(nm)

    if not dets:
        status_text = "No Disease Detected"
        status_type = "healthy"
    elif has_disease:
        status_text = ", ".join(disease_names)
        status_type = "diseased"
    else:
        status_text = ", ".join(disease_names) if disease_names else "Healthy Leaf"
        status_type = "healthy"

    return {
        "id": r["id"],
        "filename": r["filename"] or "leaf_scan.jpg",
        "timestamp": str(r["timestamp"]),
        "detections_count": r["detections_count"] or 0,
        "status_text": status_text,
        "status_type": status_type,
        "highest_confidence": round(highest_conf * 100, 1) if highest_conf else 0.0,
        "disease_names": disease_names,
        "treatment": primary_treatment,
        "detections": dets
    }


@app.get("/user/activity")
async def get_user_activity(current_user: Optional[str] = Depends(get_current_user)):
    """Returns all leaf scan history and activity metrics for the logged-in user."""
    if not current_user:
        raise HTTPException(
            status_code=401,
            detail="Please log in to view your scan activity."
        )
    db = get_db()
    user_row = db.cursor().execute(
        "SELECT id, username, created_at FROM users WHERE username = ?", (current_user,)
    ).fetchone()

    if not user_row:
        db.close()
        raise HTTPException(status_code=404, detail="User account not found.")

    rows = db.cursor().execute(
        """SELECT id, filename, detections_count, detections_json, timestamp
           FROM predictions
           WHERE user_id = ?
           ORDER BY timestamp DESC
           LIMIT 100""",
        (user_row["id"],)
    ).fetchall()
    db.close()

    scans = [parse_scan_row(r) for r in rows]
    total_scans = len(scans)
    diseased_count = sum(1 for s in scans if s["status_type"] == "diseased")
    healthy_count = sum(1 for s in scans if s["status_type"] == "healthy")

    return {
        "username": user_row["username"],
        "created_at": str(user_row["created_at"]),
        "stats": {
            "total_scans": total_scans,
            "diseased_count": diseased_count,
            "healthy_count": healthy_count
        },
        "scans": scans
    }


@app.get("/history")
async def get_history(current_user: Optional[str] = Depends(get_current_user)):
    """Compatibility endpoint for user scan history."""
    activity = await get_user_activity(current_user=current_user)
    return {
        "history": activity["scans"],
        "stats": activity["stats"],
        "username": activity["username"]
    }


@app.delete("/user/activity/{scan_id}")
async def delete_user_scan(scan_id: int, current_user: Optional[str] = Depends(get_current_user)):
    """Allows a user to delete their own past scan record."""
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    db = get_db()
    user_row = db.cursor().execute(
        "SELECT id FROM users WHERE username = ?", (current_user,)
    ).fetchone()
    if not user_row:
        db.close()
        raise HTTPException(status_code=404, detail="User account not found.")

    cur = db.cursor()
    cur.execute(
        "DELETE FROM predictions WHERE id = ? AND user_id = ?",
        (scan_id, user_row["id"])
    )
    deleted = cur.rowcount > 0
    db.commit()
    db.close()
    if not deleted:
        raise HTTPException(status_code=404, detail="Scan record not found or not owned by you.")
    return {"message": "Scan record deleted successfully."}


# ===========================
# Admin Endpoints
# ===========================
@app.get("/admin/overview")
async def get_admin_overview(admin: dict = Depends(get_current_admin)):
    """Summary metrics across users and scans."""
    db = get_db()
    cur = db.cursor()

    total_users_row = cur.execute("SELECT COUNT(*) as c FROM users WHERE role != 'admin'").fetchone()
    total_users = total_users_row["c"] if total_users_row else 0

    total_scans_row = cur.execute("SELECT COUNT(*) as c FROM predictions").fetchone()
    total_scans = total_scans_row["c"] if total_scans_row else 0

    rows = cur.execute("SELECT detections_json FROM predictions").fetchall()
    db.close()

    diseased_scans = 0
    healthy_scans = 0
    disease_counts = {}

    for r in rows:
        parsed = parse_scan_row({"id": 0, "filename": "", "timestamp": "", "detections_count": 0, "detections_json": r["detections_json"]})
        if parsed["status_type"] == "diseased":
            diseased_scans += 1
            for dname in parsed["disease_names"]:
                disease_counts[dname] = disease_counts.get(dname, 0) + 1
        else:
            healthy_scans += 1

    top_diseases = [{"name": k, "count": v} for k, v in sorted(disease_counts.items(), key=lambda x: x[1], reverse=True)[:8]]

    return {
        "admin_user": admin["username"],
        "total_users": total_users,
        "total_scans": total_scans,
        "diseased_scans": diseased_scans,
        "healthy_scans": healthy_scans,
        "top_diseases": top_diseases
    }


@app.get("/admin/users")
async def get_admin_users(admin: dict = Depends(get_current_admin)):
    """Returns list of all users with individual scan stats."""
    db = get_db()
    cur = db.cursor()

    users = cur.execute("SELECT id, username, role, created_at FROM users ORDER BY id ASC").fetchall()

    user_list = []
    for u in users:
        uid = u["id"]
        scans = cur.execute(
            "SELECT id, filename, detections_count, detections_json, timestamp FROM predictions WHERE user_id = ? ORDER BY timestamp DESC",
            (uid,)
        ).fetchall()

        parsed_scans = [parse_scan_row(s) for s in scans]
        tot = len(parsed_scans)
        dis = sum(1 for s in parsed_scans if s["status_type"] == "diseased")
        hea = sum(1 for s in parsed_scans if s["status_type"] == "healthy")
        last_scan = str(scans[0]["timestamp"]) if scans else "None"

        user_list.append({
            "id": uid,
            "username": u["username"],
            "role": u["role"] or "user",
            "created_at": str(u["created_at"]),
            "total_scans": tot,
            "diseased_count": dis,
            "healthy_count": hea,
            "last_scan_at": last_scan
        })

    db.close()
    return {"users": user_list}


@app.get("/admin/users/{user_id}/scans")
async def get_admin_user_scans(user_id: int, admin: dict = Depends(get_current_admin)):
    """Returns all scans made by a specific user with full diagnostic and medicine details."""
    db = get_db()
    cur = db.cursor()

    user = cur.execute("SELECT id, username, role, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        db.close()
        raise HTTPException(status_code=404, detail="User not found.")

    rows = cur.execute(
        "SELECT id, filename, detections_count, detections_json, timestamp FROM predictions WHERE user_id = ? ORDER BY timestamp DESC",
        (user_id,)
    ).fetchall()
    db.close()

    scans = [parse_scan_row(r) for r in rows]
    total_scans = len(scans)
    diseased_count = sum(1 for s in scans if s["status_type"] == "diseased")
    healthy_count = sum(1 for s in scans if s["status_type"] == "healthy")

    return {
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"] or "user",
            "created_at": str(user["created_at"])
        },
        "stats": {
            "total_scans": total_scans,
            "diseased_count": diseased_count,
            "healthy_count": healthy_count
        },
        "scans": scans
    }


@app.get("/admin/all-scans")
async def get_admin_all_scans(admin: dict = Depends(get_current_admin)):
    """Returns all scans across the entire system with user info joined."""
    db = get_db()
    cur = db.cursor()

    rows = cur.execute("""
        SELECT p.id, p.user_id, u.username, p.filename, p.detections_count, p.detections_json, p.timestamp
        FROM predictions p
        LEFT JOIN users u ON p.user_id = u.id
        ORDER BY p.timestamp DESC
        LIMIT 200
    """).fetchall()
    db.close()

    scans = []
    for r in rows:
        parsed = parse_scan_row(r)
        parsed["username"] = r["username"] or "Guest / Anonymous"
        parsed["user_id"] = r["user_id"]
        scans.append(parsed)

    return {"scans": scans}


@app.delete("/admin/scans/{scan_id}")
async def admin_delete_scan(scan_id: int, admin: dict = Depends(get_current_admin)):
    """Allows admin to delete any scan record."""
    db = get_db()
    cur = db.cursor()
    cur.execute("DELETE FROM predictions WHERE id = ?", (scan_id,))
    deleted = cur.rowcount > 0
    db.commit()
    db.close()
    if not deleted:
        raise HTTPException(status_code=404, detail="Scan not found.")
    return {"message": f"Scan #{scan_id} deleted successfully."}


@app.delete("/admin/users/{user_id}")
async def admin_delete_user(user_id: int, admin: dict = Depends(get_current_admin)):
    """Allows admin to delete a user account and their scan history."""
    if admin["id"] == user_id:
        raise HTTPException(status_code=400, detail="Cannot delete your own admin account.")

    db = get_db()
    cur = db.cursor()
    target = cur.execute("SELECT id, username, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if not target:
        db.close()
        raise HTTPException(status_code=404, detail="User not found.")
    if target["role"] == "admin":
        db.close()
        raise HTTPException(status_code=400, detail="Cannot delete another admin account.")

    cur.execute("DELETE FROM predictions WHERE user_id = ?", (user_id,))
    cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    db.close()
    return {"message": f"User '{target['username']}' and all their scan records deleted successfully."}


# ===========================
# Admin Endpoints
# ===========================
@app.get("/admin/overview")
async def get_admin_overview(admin: dict = Depends(get_current_admin)):
    """Summary metrics across users and scans."""
    db = get_db()
    cur = db.cursor()

    total_users_row = cur.execute("SELECT COUNT(*) as c FROM users WHERE role != 'admin'").fetchone()
    total_users = total_users_row["c"] if total_users_row else 0

    total_scans_row = cur.execute("SELECT COUNT(*) as c FROM predictions").fetchone()
    total_scans = total_scans_row["c"] if total_scans_row else 0

    rows = cur.execute("SELECT detections_json FROM predictions").fetchall()
    db.close()

    diseased_scans = 0
    healthy_scans = 0
    disease_counts = {}

    for r in rows:
        parsed = parse_scan_row({"id": 0, "filename": "", "timestamp": "", "detections_count": 0, "detections_json": r["detections_json"]})
        if parsed["status_type"] == "diseased":
            diseased_scans += 1
            for dname in parsed["disease_names"]:
                disease_counts[dname] = disease_counts.get(dname, 0) + 1
        else:
            healthy_scans += 1

    top_diseases = [{"name": k, "count": v} for k, v in sorted(disease_counts.items(), key=lambda x: x[1], reverse=True)[:8]]

    return {
        "admin_user": admin["username"],
        "total_users": total_users,
        "total_scans": total_scans,
        "diseased_scans": diseased_scans,
        "healthy_scans": healthy_scans,
        "top_diseases": top_diseases
    }


@app.get("/admin/users")
async def get_admin_users(admin: dict = Depends(get_current_admin)):
    """Returns list of all users with individual scan stats."""
    db = get_db()
    cur = db.cursor()

    users = cur.execute("SELECT id, username, role, created_at FROM users ORDER BY id ASC").fetchall()

    user_list = []
    for u in users:
        uid = u["id"]
        scans = cur.execute(
            "SELECT id, filename, detections_count, detections_json, timestamp FROM predictions WHERE user_id = ? ORDER BY timestamp DESC",
            (uid,)
        ).fetchall()

        parsed_scans = [parse_scan_row(s) for s in scans]
        tot = len(parsed_scans)
        dis = sum(1 for s in parsed_scans if s["status_type"] == "diseased")
        hea = sum(1 for s in parsed_scans if s["status_type"] == "healthy")
        last_scan = str(scans[0]["timestamp"]) if scans else "None"

        user_list.append({
            "id": uid,
            "username": u["username"],
            "role": u["role"] or "user",
            "created_at": str(u["created_at"]),
            "total_scans": tot,
            "diseased_count": dis,
            "healthy_count": hea,
            "last_scan_at": last_scan
        })

    db.close()
    return {"users": user_list}


@app.get("/admin/users/{user_id}/scans")
async def get_admin_user_scans(user_id: int, admin: dict = Depends(get_current_admin)):
    """Returns all scans made by a specific user with full diagnostic and medicine details."""
    db = get_db()
    cur = db.cursor()

    user = cur.execute("SELECT id, username, role, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        db.close()
        raise HTTPException(status_code=404, detail="User not found.")

    rows = cur.execute(
        "SELECT id, filename, detections_count, detections_json, timestamp FROM predictions WHERE user_id = ? ORDER BY timestamp DESC",
        (user_id,)
    ).fetchall()
    db.close()

    scans = [parse_scan_row(r) for r in rows]
    total_scans = len(scans)
    diseased_count = sum(1 for s in scans if s["status_type"] == "diseased")
    healthy_count = sum(1 for s in scans if s["status_type"] == "healthy")

    return {
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"] or "user",
            "created_at": str(user["created_at"])
        },
        "stats": {
            "total_scans": total_scans,
            "diseased_count": diseased_count,
            "healthy_count": healthy_count
        },
        "scans": scans
    }


@app.get("/admin/all-scans")
async def get_admin_all_scans(admin: dict = Depends(get_current_admin)):
    """Returns all scans across the entire system with user info joined."""
    db = get_db()
    cur = db.cursor()

    rows = cur.execute("""
        SELECT p.id, p.user_id, u.username, p.filename, p.detections_count, p.detections_json, p.timestamp
        FROM predictions p
        LEFT JOIN users u ON p.user_id = u.id
        ORDER BY p.timestamp DESC
        LIMIT 200
    """).fetchall()
    db.close()

    scans = []
    for r in rows:
        parsed = parse_scan_row(r)
        parsed["username"] = r["username"] or "Guest / Anonymous"
        parsed["user_id"] = r["user_id"]
        scans.append(parsed)

    return {"scans": scans}


@app.delete("/admin/scans/{scan_id}")
async def admin_delete_scan(scan_id: int, admin: dict = Depends(get_current_admin)):
    """Allows admin to delete any scan record."""
    db = get_db()
    cur = db.cursor()
    cur.execute("DELETE FROM predictions WHERE id = ?", (scan_id,))
    deleted = cur.rowcount > 0
    db.commit()
    db.close()
    if not deleted:
        raise HTTPException(status_code=404, detail="Scan not found.")
    return {"message": f"Scan #{scan_id} deleted successfully."}


@app.delete("/admin/users/{user_id}")
async def admin_delete_user(user_id: int, admin: dict = Depends(get_current_admin)):
    """Allows admin to delete a user account and their scan history."""
    if admin["id"] == user_id:
        raise HTTPException(status_code=400, detail="Cannot delete your own admin account.")

    db = get_db()
    cur = db.cursor()
    target = cur.execute("SELECT id, username, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if not target:
        db.close()
        raise HTTPException(status_code=404, detail="User not found.")
    if target["role"] == "admin":
        db.close()
        raise HTTPException(status_code=400, detail="Cannot delete another admin account.")

    cur.execute("DELETE FROM predictions WHERE user_id = ?", (user_id,))
    cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    db.close()
    return {"message": f"User '{target['username']}' and all their scan records deleted successfully."}


# ===========================
# Medicine Knowledgebase
# (Cassava + Corn + Tomato + Rice)
# ===========================
MEDICINE_KNOWLEDGEBASE = {
    "Cassava Bacterial Blight": {
        "severity": "High",
        "chemical_medicine": "Copper Oxychloride 50% WP",
        "organic_medicine": "Neem Oil 10,000 PPM + Pseudomonas fluorescens",
        "price": "\u20b9320 / kg",
        "tank_dose": "3g per Liter water",
        "drone_dose": "600ml per Acre",
        "steps": [
            "Remove and safely burn severely infected leaf branches.",
            "Spray Copper Oxychloride 50% WP (3g/L) during early morning or cool evening.",
            "Apply Pseudomonas fluorescens (10g/L) as a bio-control agent after 7 days.",
            "Avoid flood or overhead sprinkler irrigation to prevent bacteria splashing."
        ]
    },
    "Cassava Brown Leaf Spot": {
        "severity": "Medium",
        "chemical_medicine": "Mancozeb 75% WP",
        "organic_medicine": "Trichoderma viride bio-fungicide",
        "price": "\u20b9260 / kg",
        "tank_dose": "2.5g per Liter water",
        "drone_dose": "500ml per Acre",
        "steps": [
            "Clear and collect fallen diseased leaves from field soil.",
            "Foliar spray of Mancozeb 75% WP (2.5g/L) across the foliage.",
            "Repeat application every 10-12 days during high humidity or rain.",
            "Maintain optimal plant-to-plant spacing for healthy air movement."
        ]
    },
    "Cassava Healthy": {
        "severity": "Healthy",
        "chemical_medicine": "None required",
        "organic_medicine": "Panchagavya (Organic growth booster)",
        "price": "N/A",
        "tank_dose": "30ml Panchagavya / L water",
        "drone_dose": "1.5L per Acre",
        "steps": [
            "Plant is healthy with no pathogen detected.",
            "Continue periodic scouting every 14 days.",
            "Spray Panchagavya or Vermicompost wash as a preventive booster."
        ]
    },
    "Cassava Mosaic": {
        "severity": "High",
        "chemical_medicine": "Imidacloprid 17.8% SL (Vector control)",
        "organic_medicine": "Sticky Yellow Traps + Neem Seed Kernel Extract (NSKE 5%)",
        "price": "\u20b9280 / 100ml",
        "tank_dose": "0.5ml per Liter water",
        "drone_dose": "100ml per Acre",
        "steps": [
            "Uproot and destroy vector-carrying infected plants immediately.",
            "Install 15 Yellow Sticky Traps per acre to control Whiteflies (Bemisia tabaci).",
            "Spray Imidacloprid 17.8% SL (0.5ml/L) to suppress insect vectors.",
            "Use stem cuttings exclusively from virus-free certified crops next season."
        ]
    },
    "Cassava Root Rot": {
        "severity": "High",
        "chemical_medicine": "Carbendazim 50% WP / Ridomil Gold",
        "organic_medicine": "Trichoderma harzianum soil drenching",
        "price": "\u20b9410 / kg",
        "tank_dose": "2g per Liter water (Soil Drench)",
        "drone_dose": "Soil Application 1kg/Acre",
        "steps": [
            "Improve drainage channels immediately; root rot thrives in stagnant water.",
            "Drench soil around plant base with Carbendazim 50% WP (2g/L).",
            "Apply Trichoderma bio-agent enriched with Farm Yard Manure (FYM).",
            "Discard rotten tubers and avoid planting in water-logged fields."
        ]
    },
    "Corn Brown Spots": {
        "severity": "Medium",
        "chemical_medicine": "Propiconazole 25% EC (Tilt)",
        "organic_medicine": "Bacillus subtilis bio-fungicide",
        "price": "\u20b9650 / Liter",
        "tank_dose": "1ml per Liter water",
        "drone_dose": "300ml per Acre",
        "steps": [
            "Spray Propiconazole 25% EC at initial appearance of dark spots.",
            "Ensure complete leaf coverage on both upper and lower leaf surfaces.",
            "Re-spray after 14 days if wet weather continues.",
            "Rotate crop with legume crops like cowpea or groundnut next season."
        ]
    },
    "Corn Charcoal": {
        "severity": "High",
        "chemical_medicine": "Thiram 75% WS / Carbendazim",
        "organic_medicine": "Trichoderma viride + Soil Moisture Management",
        "price": "\u20b9180 / kg",
        "tank_dose": "2g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Avoid severe moisture stress during grain filling stage through timely irrigation.",
            "Soil drenching around crop base with Trichoderma viride.",
            "Remove and burn leftover crop stubble after grain harvest.",
            "Maintain balanced Potash fertilizer application."
        ]
    },
    "Corn Chlorotic Leaf Spot": {
        "severity": "Medium",
        "chemical_medicine": "Mancozeb 75% WP + Zinc Sulfate",
        "organic_medicine": "Pseudomonas fluorescens 1%",
        "price": "\u20b9260 / kg",
        "tank_dose": "2.5g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Foliar spray of Mancozeb 75% WP (2.5g/L) + Zinc Sulfate (1g/L).",
            "Repeat spray after 10 days if chlorotic streaks persist.",
            "Keep field free of weed hosts around field borders."
        ]
    },
    "Corn Gray leaf spot": {
        "severity": "High",
        "chemical_medicine": "Azoxystrobin 23% SC (Amistar)",
        "organic_medicine": "Copper Hydroxide organic formulation",
        "price": "\u20b9900 / Liter",
        "tank_dose": "1ml per Liter water",
        "drone_dose": "250ml per Acre",
        "steps": [
            "Spray Azoxystrobin 23% SC at initial detection on lower leaves.",
            "Repeat after 15 to 20 days under cloudy or damp weather conditions.",
            "Practice deep plowing of crop residues before next planting."
        ]
    },
    "Corn Healthy": {
        "severity": "Healthy",
        "chemical_medicine": "None required",
        "organic_medicine": "Vermicompost Tea spray",
        "price": "N/A",
        "tank_dose": "N/A",
        "drone_dose": "N/A",
        "steps": [
            "Crop foliage is clean and healthy.",
            "Maintain proper fertilizer schedule (NPK: 120:60:40).",
            "Scout weekly for fall armyworm or leaf spots."
        ]
    },
    "Corn Insects Damages": {
        "severity": "High",
        "chemical_medicine": "Chlorantraniliprole 18.5% SC (Coragen) / Emamectin Benzoate",
        "organic_medicine": "Bacillus thuringiensis (Bt) + Neem Oil 1500 PPM",
        "price": "\u20b91200 / 100ml",
        "tank_dose": "0.4ml per Liter water",
        "drone_dose": "60ml per Acre",
        "steps": [
            "Spray Chlorantraniliprole 18.5% SC directly into the crop whorl cone.",
            "Set up 10 Pheromone Traps per acre for adult moth monitoring.",
            "Apply Bt formulation (2g/L) or Metarhizium anisopliae as organic pest control.",
            "Re-examine crop in 7 days for new egg masses or fresh feeding holes."
        ]
    },
    "Corn Mildew": {
        "severity": "High",
        "chemical_medicine": "Metalaxyl 8% + Mancozeb 64% WP (Ridomil Gold)",
        "organic_medicine": "Bio-fungicide Trichoderma viride seed & leaf treatment",
        "price": "\u20b9410 / kg",
        "tank_dose": "2.5g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Spray Metalaxyl + Mancozeb (2.5g/L) at initial downy mildew symptoms.",
            "Rogue out severely stunted or deformed downy plants.",
            "Avoid high seed planting density to reduce canopy micro-humidity."
        ]
    },
    "Corn Purple Discoloration": {
        "severity": "Low",
        "chemical_medicine": "DAP / 19-19-19 Foliar Spray (Nutrient, not a pathogen)",
        "organic_medicine": "Rock Phosphate + Bone Meal soil application",
        "price": "\u20b935 / kg",
        "tank_dose": "10g per Liter water (Foliar spray)",
        "drone_dose": "1kg per Acre",
        "steps": [
            "Purple tint indicates Phosphorus deficiency during cold weather or acidic soil.",
            "Spray 19-19-19 water soluble fertilizer (10g/L) or 2% DAP solution.",
            "Ensure root zone moisture is adequate to allow phosphorus uptake."
        ]
    },
    "Corn Smut": {
        "severity": "Medium",
        "chemical_medicine": "Propiconazole 25% EC / Carboxin 75% WP",
        "organic_medicine": "Copper Sulfate + Lime mixture (Bordeaux Spray)",
        "price": "\u20b9650 / Liter",
        "tank_dose": "1ml per Liter water",
        "drone_dose": "300ml per Acre",
        "steps": [
            "Carefully cut off smut galls into a plastic bag before they burst black spores.",
            "Burn or bury galls deep away from agricultural land.",
            "Spray Propiconazole on neighboring plants as protective barrier."
        ]
    },
    "Corn Streak": {
        "severity": "High",
        "chemical_medicine": "Imidacloprid 17.8% SL / Thiamethoxam 25% WG",
        "organic_medicine": "Neem Oil 10,000 PPM + Yellow sticky cards",
        "price": "\u20b9280 / 100ml",
        "tank_dose": "0.3ml per Liter water",
        "drone_dose": "80ml per Acre",
        "steps": [
            "Target leafhopper vectors with Thiamethoxam or Imidacloprid insecticide.",
            "Remove streak-infected plants promptly.",
            "Keep border areas clear of wild grass hosts."
        ]
    },
    "Corn Stripe": {
        "severity": "Medium",
        "chemical_medicine": "Dimethoate 30% EC (Vector control)",
        "organic_medicine": "Verticillium lecanii bio-insecticide",
        "price": "\u20b9340 / Liter",
        "tank_dose": "1.7ml per Liter water",
        "drone_dose": "350ml per Acre",
        "steps": [
            "Control planthopper vector insects to halt secondary disease spread.",
            "Apply foliar spray of Dimethoate 30% EC or Neem formulation.",
            "Practice balanced nitrogen fertilization."
        ]
    },
    "Corn Violet Decoloration": {
        "severity": "Low",
        "chemical_medicine": "NPK 13-0-45 / Micronutrient mixture",
        "organic_medicine": "Seaweed Extract foliar spray",
        "price": "\u20b9120 / kg",
        "tank_dose": "5g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Foliar application of micronutrient mixture + 13-0-45 potassium nitrate.",
            "Check soil pH and correct acidity with agricultural lime if necessary.",
            "Provide light irrigation if dry weather is causing stress."
        ]
    },
    "Corn Yellow Spots": {
        "severity": "Medium",
        "chemical_medicine": "Mancozeb 75% WP / Zineb 75% WP",
        "organic_medicine": "Garlic extract spray (Organic antifungal)",
        "price": "\u20b9260 / kg",
        "tank_dose": "2.5g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Spray Mancozeb 75% WP uniformly across infected plants.",
            "Repeat spray after 12-14 days if yellow spots spread.",
            "Destroy crop debris post harvest."
        ]
    },
    "Corn Yellowing": {
        "severity": "Low",
        "chemical_medicine": "Urea Foliar Spray 1-2% (Nutrient deficiency)",
        "organic_medicine": "Vermicompost top dressing + Jeevamrutham",
        "price": "\u20b928 / kg",
        "tank_dose": "15g Urea per Liter water",
        "drone_dose": "1.5kg Urea per Acre",
        "steps": [
            "Yellowing from lower leaves upward indicates Nitrogen deficiency.",
            "Foliar spray of 1.5% Urea solution in early morning.",
            "Top dress Urea near plant base followed by light watering."
        ]
    },
    "Corn leaf blight": {
        "severity": "High",
        "chemical_medicine": "Mancozeb 75% WP / Tebeconazole 250 EC",
        "organic_medicine": "Pseudomonas fluorescens 1% WP",
        "price": "\u20b9260 / kg",
        "tank_dose": "2.5g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Apply Mancozeb 75% WP or Tebuconazole at earliest lesion detection.",
            "Repeat application at 14-day intervals during moist weather.",
            "Plow stubble deep into soil after harvest."
        ]
    },
    "Corn rust leaf": {
        "severity": "Medium",
        "chemical_medicine": "Propiconazole 25% EC (Tilt) / Dithane M-45",
        "organic_medicine": "Sulfur 80% WDG organic spray",
        "price": "\u20b9650 / Liter",
        "tank_dose": "1ml per Liter water",
        "drone_dose": "300ml per Acre",
        "steps": [
            "Spray Propiconazole 25% EC as reddish rust pustules emerge.",
            "Maintain clean field boundaries and remove wild grass hosts.",
            "Re-treat in 14 days if rust severity increases."
        ]
    },
    "Tomato Brown Spots": {
        "severity": "Medium",
        "chemical_medicine": "Chlorothalonil 75% WP (Kavach)",
        "organic_medicine": "Copper Hydroxide / Neem Seed Extract",
        "price": "\u20b9380 / kg",
        "tank_dose": "2g per Liter water",
        "drone_dose": "400g per Acre",
        "steps": [
            "Prune infected lower foliage to reduce humidity and spore splash.",
            "Foliar spray Chlorothalonil 75% WP (2g/L).",
            "Stake tomato plants upright to improve sun exposure and airflow."
        ]
    },
    "Tomato bacterial wilt": {
        "severity": "High",
        "chemical_medicine": "Streptocycline (100 PPM) + Copper Oxychloride 50% WP",
        "organic_medicine": "Pseudomonas fluorescens soil drenching",
        "price": "\u20b9320 / kg",
        "tank_dose": "0.1g Streptocycline + 2.5g Copper Oxychloride / Liter",
        "drone_dose": "500g COC per Acre",
        "steps": [
            "Uproot and burn wilted plants immediately to contain soil bacteria.",
            "Drench surrounding soil thoroughly with Streptocycline + Copper solution.",
            "Practice crop rotation with non-solanaceous crops (e.g. Maize/Beans) for 2 years."
        ]
    },
    "Tomato blight leaf": {
        "severity": "High",
        "chemical_medicine": "Metalaxyl 8% + Mancozeb 64% WP / Cymoxanil",
        "organic_medicine": "Copper Sulfate + Lime (Bordeaux mixture 1%)",
        "price": "\u20b9410 / kg",
        "tank_dose": "2.5g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Spray Metalaxyl + Mancozeb (2.5g/L) immediately upon spotting brown water-soaked spots.",
            "Repeat every 7-10 days under rainy or high fog weather.",
            "Avoid leaf wetting during irrigation; use drip lines."
        ]
    },
    "Tomato healthy": {
        "severity": "Healthy",
        "chemical_medicine": "None required",
        "organic_medicine": "Panchagavya 3% spray",
        "price": "N/A",
        "tank_dose": "30ml per Liter water",
        "drone_dose": "1.5L per Acre",
        "steps": [
            "Tomato crop is healthy.",
            "Continue periodic field inspection every 7-10 days.",
            "Apply balanced fertilizer and micronutrients."
        ]
    },
    "Tomato leaf mosaic virus": {
        "severity": "High",
        "chemical_medicine": "Imidacloprid 17.8% SL (Vector control)",
        "organic_medicine": "Milk Solution Spray (10% skimmed milk) + Yellow Traps",
        "price": "\u20b9280 / 100ml",
        "tank_dose": "0.3ml per Liter water",
        "drone_dose": "80ml per Acre",
        "steps": [
            "Discard mosaic-mottled plants in sealed bags.",
            "Disinfect hands and farming tools with trisodium phosphate solution.",
            "Control aphid vectors with Imidacloprid or Neem Oil spray."
        ]
    },
    "Tomato leaf yellow virus": {
        "severity": "High",
        "chemical_medicine": "Thiamethoxam 25% WG / Spiromesifen 22.9% SC",
        "organic_medicine": "Neem Oil 10,000 PPM + Blue & Yellow Sticky Traps",
        "price": "\u20b9360 / 100g",
        "tank_dose": "0.5g per Liter water",
        "drone_dose": "100g per Acre",
        "steps": [
            "Whitefly vector control is essential: spray Thiamethoxam 25% WG.",
            "Install yellow sticky traps (20 traps/acre) at canopy height.",
            "Use reflective mulch to deter whiteflies during early seedling stage."
        ]
    },
    # ===========================
    # RICE DISEASE ENTRIES
    # ===========================
    "Rice Blast": {
        "severity": "High",
        "chemical_medicine": "Tricyclazole 75% WP (Beam) / Isoprothiolane 40% EC",
        "organic_medicine": "Pseudomonas fluorescens 1% WP + Silica foliar spray",
        "price": "\u20b9480 / kg",
        "tank_dose": "0.6g per Liter water",
        "drone_dose": "120g per Acre",
        "steps": [
            "Spray Tricyclazole 75% WP (0.6g/L) at first sign of diamond-shaped lesions on leaves.",
            "Target both leaf blast and neck blast stages (booting to heading stage critical).",
            "Repeat after 10-12 days if weather remains humid and warm (25-28°C).",
            "Avoid excess Nitrogen fertilizer which promotes blast susceptibility.",
            "Maintain optimal water level (2-3cm) in paddy field during vegetative phase."
        ]
    },
    "Rice Brown Spot": {
        "severity": "Medium",
        "chemical_medicine": "Mancozeb 75% WP / Propiconazole 25% EC",
        "organic_medicine": "Pseudomonas fluorescens 2% WP foliar spray",
        "price": "\u20b9260 / kg",
        "tank_dose": "2.5g per Liter water",
        "drone_dose": "500g per Acre",
        "steps": [
            "Spray Mancozeb 75% WP (2.5g/L) at tillering and booting stage.",
            "Brown spot is associated with Potassium deficiency — apply K2O 30 kg/acre.",
            "Repeat spray every 12-14 days during humid weather.",
            "Use certified disease-free seed for next season planting."
        ]
    },
    "Rice Bacterial Blight": {
        "severity": "High",
        "chemical_medicine": "Copper Oxychloride 50% WP + Streptocycline (100 PPM)",
        "organic_medicine": "Pseudomonas fluorescens soil + foliar drenching",
        "price": "\u20b9320 / kg",
        "tank_dose": "3g COC + 0.1g Streptocycline per Liter",
        "drone_dose": "600g COC per Acre",
        "steps": [
            "Remove and destroy wilted or water-soaked leaves immediately.",
            "Spray Copper Oxychloride + Streptocycline solution in early morning.",
            "Avoid flood irrigation after bacterial blight detection — switch to intermittent irrigation.",
            "Do not apply excess Nitrogen after disease is detected.",
            "Use resistant varieties like IR-64, Swarna Sub-1 for future seasons."
        ]
    },
    "Rice Sheath Rot": {
        "severity": "High",
        "chemical_medicine": "Carbendazim 50% WP / Propiconazole 25% EC",
        "organic_medicine": "Trichoderma viride 1% WP soil application",
        "price": "\u20b9390 / kg",
        "tank_dose": "1g per Liter water",
        "drone_dose": "250g per Acre",
        "steps": [
            "Spray Carbendazim 50% WP (1g/L) targeting the sheath area at booting stage.",
            "Avoid dense plant spacing to improve air circulation around sheath.",
            "Drain field and allow soil to dry briefly to reduce fungal humidity.",
            "Treat seeds with Trichoderma viride before sowing next crop."
        ]
    },
    "Rice Neck Rot": {
        "severity": "High",
        "chemical_medicine": "Tricyclazole 75% WP / Hexaconazole 5% SC",
        "organic_medicine": "Pseudomonas fluorescens 2% WP + Silicon micronutrient",
        "price": "\u20b9520 / 100g",
        "tank_dose": "0.6g per Liter water",
        "drone_dose": "120g per Acre",
        "steps": [
            "Preventive spray of Tricyclazole at boot leaf stage (10 days before heading).",
            "Repeat spray at 50% heading stage — this is the most critical window.",
            "Neck rot leads to white ear/empty panicle — act fast before heading.",
            "Avoid late Nitrogen application near flowering stage."
        ]
    },
    "Rice Tungro": {
        "severity": "High",
        "chemical_medicine": "Carbofuran 3G (Soil application) / Imidacloprid 17.8% SL",
        "organic_medicine": "Neem Oil 10,000 PPM + Yellow sticky traps for leafhopper control",
        "price": "\u20b9280 / 100ml",
        "tank_dose": "0.5ml per Liter water",
        "drone_dose": "100ml per Acre",
        "steps": [
            "Control green leafhopper (Nephotettix virescens) vector with Carbofuran 3G at transplanting.",
            "Spray Imidacloprid 17.8% SL (0.5ml/L) to suppress leafhopper populations.",
            "Roguing: uproot and destroy tungro-infected orange/yellow plants promptly.",
            "Install 15-20 yellow sticky traps per acre for leafhopper monitoring.",
            "Use tungro-tolerant varieties (TKM9, IR-36) for future planting."
        ]
    },
    "Rice Healthy": {
        "severity": "Healthy",
        "chemical_medicine": "None required",
        "organic_medicine": "Panchagavya 3% + Jeevamrutham foliar spray",
        "price": "N/A",
        "tank_dose": "30ml Panchagavya / L water",
        "drone_dose": "1.5L per Acre",
        "steps": [
            "Rice crop is healthy with no pathogen detected.",
            "Maintain balanced NPK (120:60:40 kg/acre) at appropriate growth stages.",
            "Scout crop weekly for leafhoppers, brown planthoppers, or early blast lesions.",
            "Spray Panchagavya 3% fortnightly as preventive plant immunity booster."
        ]
    }
}

# ===========================
# AI Chatbot (Gemini + Offline Fallback)
# ===========================
def generate_offline_reply(message: str, context: Optional[str] = "") -> str:
    msg_lower = message.lower()
    ctx = context.strip() if context else ""
    
    matched_disease = None
    if ctx:
        ctx_first = ctx.split(",")[0].strip()
        if ctx_first in MEDICINE_KNOWLEDGEBASE:
            matched_disease = ctx_first
    if not matched_disease:
        for disease_name in MEDICINE_KNOWLEDGEBASE.keys():
            if disease_name.lower() in msg_lower:
                matched_disease = disease_name
                break
    if not matched_disease:
        # Word-overlap fuzzy match (e.g. "tomato blight" -> "Tomato blight leaf")
        ignore = {"leaf", "spots", "spot", "disease", "medicine", "treatment", "help", "for", "how", "what", "is", "the", "cure", "control", "spray", "in", "on"}
        msg_words = {w for w in msg_lower.replace("?", " ").replace(",", " ").split() if len(w) >= 3 and w not in ignore}
        best_score = 0
        for disease_name in MEDICINE_KNOWLEDGEBASE.keys():
            d_words = {w for w in disease_name.lower().split() if len(w) >= 3}
            score = len(msg_words & d_words)
            if score >= 2 and score > best_score:
                best_score = score
                matched_disease = disease_name
                
    if matched_disease:
        info = MEDICINE_KNOWLEDGEBASE[matched_disease]
        steps_str = "\n".join([f"• {s}" for s in info.get("steps", [])])
        return (
            f"🌱 **{matched_disease} Guide (Offline Mode)**\n\n"
            f"• **Severity:** {info.get('severity')}\n"
            f"• **Chemical Treatment:** {info.get('chemical_medicine')}\n"
            f"• **Organic Treatment:** {info.get('organic_medicine')}\n"
            f"• **Tank Dosage:** {info.get('tank_dose')}\n"
            f"• **Drone Dosage:** {info.get('drone_dose')}\n"
            f"• **Estimated Price:** {info.get('price')}\n\n"
            f"**Recommended Steps:**\n{steps_str}\n\n"
            f"💡 *Tip: To enable live Google Gemini AI, set `GEMINI_API_KEY=your_key` in `.env` file in the backend directory.*"
        )

    if any(w in msg_lower for w in ["hi", "hello", "vanakkam", "hey", "who are you", "leafscout", "assist", "வணக்கம்", "ஹாய்", "enna", "pandarthu", "pandrathu", "epdi", "help", "how", "what to do", "solu", "சொல்லு", "வேலை"]):
        return (
            "🌿 **LeafScout Assistant - பயன்பாட்டு வழிகாட்டி (Guide):**\n\n"
            "1️⃣ **இலை போட்டோ ஸ்கேன் செய்ய (Scan Leaf):**\n"
            "   பயிரின் பாதிக்கப்பட்ட இலையை போட்டோ எடுத்து அல்லது Upload செய்து **Scan Plant Leaf** கிளிக் செய்யுங்கள். நோய் கண்டறியப்பட்டு மருந்து விவரங்கள் வரும்!\n\n"
            "2️⃣ **நோய்கள் & மருந்துகள் பற்றி கேட்க (Ask Diseases):**\n"
            "   *Cassava Mosaic*, *Cassava Root Rot*, *Corn Brown Spots*, *Tomato Yellow Virus* போன்ற எந்த நோய் பற்றியும் நேரடியாகக் கேட்கலாம்.\n\n"
            "3️⃣ **Live Gemini AI வசதிக்கு (Live AI Chat):**\n"
            "   [Google AI Studio](https://aistudio.google.com/app/apikey) மூலம் இலவச API Key எடுத்து `backend/.env` கோப்பில் `GEMINI_API_KEY=your_key` எனச் சேர்த்து சேமிக்கவும்."
        )

    if any(w in msg_lower for w in ["fertilizer", "manure", "organic", "neem", "panchagavya", "pest", "disease", "உரம்", "மருந்து", "பூச்சி", "நோய்", "மருந்துகள்"]):
        return (
            "🌾 **General Organic Crop Care Tips / இயற்கை விவசாய குறிப்புகள்:**\n"
            "1. **Neem Oil (10,000 PPM):** Organic spray (5ml/L) against sucking pests like whiteflies & aphids.\n"
            "2. **Pseudomonas fluorescens / Trichoderma:** Bio-control agents effective against fungal & bacterial wilts.\n"
            "3. **Panchagavya:** 3% foliar spray boosts plant immunity and growth.\n\n"
            "💡 *Set `GEMINI_API_KEY` in `.env` for personalized Gemini AI suggestions.*"
        )

    available = ", ".join(list(MEDICINE_KNOWLEDGEBASE.keys()))
    return (
        f"🤖 **LeafScout Assistant (Offline Mode)**\n\n"
        f"I received your query: \"{message}\"\n\n"
        f"Currently `GEMINI_API_KEY` is not configured in `backend/.env` file.\n\n"
        f"**Diseases in Knowledgebase:**\n{available}\n\n"
        f"⚙️ **How to enable Google Gemini AI Chatbot:**\n"
        f"1. Get a free API key from [Google AI Studio](https://aistudio.google.com/app/apikey).\n"
        f"2. Open `backend/.env` file.\n"
        f"3. Set `GEMINI_API_KEY=your_key_here`\n"
        f"4. Save the file and send your chat message again!"
    )


@app.post("/chat")
async def chat(req: ChatRequest):
    load_env_file()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()

    if not api_key:
        reply = generate_offline_reply(req.message, req.context)
        return JSONResponse({"reply": reply})

    system_prompt = (
        "You are LeafScout AI, an expert agricultural assistant specializing in plant diseases, "
        "crop health management, organic and chemical treatments, dosage guidelines, and Indian farming practices. "
        "Be concise, practical, and helpful. Respond in the same language the user writes (Tamil, Tanglish, or English)."
    )

    if req.context and req.context.strip():
        system_prompt += f"\n\nCurrent scan context — diseases detected in this session: {req.context}. "
        system_prompt += "When relevant, tailor advice to these specific diseases."

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": f"{system_prompt}\n\nUser question: {req.message}"}]
            }
        ],
        "generationConfig": {
            "maxOutputTokens": 4096,
            "temperature": 0.7,
            "topP": 0.9
        }
    }

    models = [
        "gemini-flash-lite-latest",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-flash-latest"
    ]
    reply = None
    last_error = None
    
    for model_name in models:
        try:
            resp = http_requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}",
                json=payload,
                timeout=20
            )
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates and "content" in candidates[0]:
                    parts = candidates[0]["content"].get("parts", [])
                    text_parts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text") and not p.get("thought")]
                    if text_parts:
                        reply = "\n".join(text_parts).strip()
                        break
            else:
                last_error = f"{model_name}: HTTP {resp.status_code}"
                print(f"⚠️ Gemini {model_name} response status: {resp.status_code} - {resp.text[:160]}")
        except Exception as model_err:
            last_error = f"{model_name}: {model_err}"
            print(f"⚠️ Gemini {model_name} exception: {model_err}")
            continue

    if not reply:
        print(f"❌ All Gemini models failed. Last error: {last_error}. Falling back to offline assistant.")
        offline_info = generate_offline_reply(req.message, req.context)
        reply = f"⚠️ Gemini Live AI is temporarily unreachable. Using Offline Assistant:\n\n{offline_info}"

    return {"reply": reply}





# ===========================
# Health Check (Render)
# ===========================
@app.get("/health")
def health_check():
    load_env_file()
    return {
        "status": "ok",
        "main_model_loaded": model is not None,
        "rice_model_loaded": rice_model is not None,
        "gemini_configured": bool(os.environ.get("GEMINI_API_KEY", "").strip())
    }


# ===========================
# Get Class Names
# ===========================
@app.get("/classes")
def get_classes():
    if model is None:
        raise HTTPException(status_code=503, detail="Main YOLO model not loaded.")
    return {"classes": list(model.names.values())}

# ===========================
# Get Medicine Knowledgebase
# ===========================
@app.get("/medicines")
def get_medicines():
    return MEDICINE_KNOWLEDGEBASE

# ===========================
# Prediction API
# ===========================
@app.post("/predict")
async def predict(
    file: UploadFile = File(...),
    current_user: Optional[str] = Depends(get_current_user)
):
    if model is None:
        raise HTTPException(status_code=503, detail="Main YOLO model is not loaded on the server.")
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file must be an image.")

    contents = await file.read()

    try:
        image = Image.open(io.BytesIO(contents)).convert("RGB")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid image.")

    # Validate if image is a plant leaf (Filter Out-of-Distribution inputs like human faces)
    is_valid, error_code, error_msg = validate_input_image(image)
    if not is_valid:
        return JSONResponse({
            "is_plant": False,
            "error_code": error_code,
            "message": error_msg,
            "filename": file.filename,
            "image_width": image.width,
            "image_height": image.height,
            "detections_count": 0,
            "detections": []
        })

    results = model.predict(image, conf=CONF_THRESHOLD, verbose=False)
    result  = results[0]

    detections = []
    for box in result.boxes:
        cls_id     = int(box.cls[0])
        conf       = float(box.conf[0])
        x1, y1, x2, y2 = box.xyxy[0].tolist()
        class_name = model.names[cls_id]

        treatment_info = MEDICINE_KNOWLEDGEBASE.get(class_name, {
            "severity": "Unknown",
            "chemical_medicine": "Copper Oxychloride or Mancozeb",
            "organic_medicine": "Neem Oil spray",
            "price": "Contact Agrochemical Dealer",
            "tank_dose": "2g per Liter water",
            "drone_dose": "500ml per Acre",
            "steps": ["Consult local agricultural officer for specific advice."]
        })

        detections.append({
            "class_id":   cls_id,
            "class_name": class_name,
            "confidence": round(conf, 4),
            "treatment":  treatment_info,
            "bbox": {
                "x1": round(x1, 2),
                "y1": round(y1, 2),
                "x2": round(x2, 2),
                "y2": round(y2, 2)
            }
        })

    # Save prediction history to Database
    try:
        db = get_db()
        user_id = None
        if current_user:
            user_row = db.cursor().execute(
                "SELECT id FROM users WHERE username = ?", (current_user,)
            ).fetchone()
            if user_row:
                user_id = user_row["id"]

        db.cursor().execute(
            "INSERT INTO predictions (user_id, filename, detections_count, detections_json) VALUES (?, ?, ?, ?)",
            (user_id, file.filename, len(detections), json.dumps(detections))
        )
        db.commit()
        db.close()
    except Exception as err:
        print("❌ DB Save error:", err)

    return JSONResponse({
        "filename":         file.filename,
        "image_width":      image.width,
        "image_height":     image.height,
        "detections_count": len(detections),
        "detections":       detections,
        "saved_to_user":    current_user
    })


# ===========================
# Rice Classes Endpoint
# ===========================
@app.get("/classes-rice")
def get_rice_classes():
    """Returns supported rice disease class names from the rice model."""
    if rice_model is None:
        raise HTTPException(
            status_code=503,
            detail="Rice model not loaded. Train it using rice_disease_train.ipynb and place rice_best.pt in backend/checkpoints/."
        )
    return {"classes": list(rice_model.names.values()), "model": "rice_best.pt"}


# ===========================
# Rice Prediction API
# ===========================
@app.post("/predict-rice")
async def predict_rice(
    file: UploadFile = File(...),
    current_user: Optional[str] = Depends(get_current_user)
):
    """
    Dedicated rice leaf disease prediction endpoint.
    Uses the rice-specific YOLOv8n model (rice_best.pt).
    Supports: Rice Blast, Brown Spot, Bacterial Blight, Sheath Rot, Neck Rot, Tungro, Healthy.
    """
    if rice_model is None:
        raise HTTPException(
            status_code=503,
            detail="Rice model not loaded. Train it using rice_disease_train.ipynb and place rice_best.pt in backend/checkpoints/."
        )

    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file must be an image.")

    contents = await file.read()

    try:
        image = Image.open(io.BytesIO(contents)).convert("RGB")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid image file.")

    # OOD Validation — reject faces, diagrams, etc.
    is_valid, error_code, error_msg = validate_input_image(image)
    if not is_valid:
        return JSONResponse({
            "is_plant": False,
            "error_code": error_code,
            "message": error_msg,
            "crop": "Rice",
            "filename": file.filename,
            "image_width": image.width,
            "image_height": image.height,
            "detections_count": 0,
            "detections": []
        })

    results = rice_model.predict(image, conf=CONF_THRESHOLD, verbose=False)
    result  = results[0]

    detections = []
    for box in result.boxes:
        cls_id     = int(box.cls[0])
        conf       = float(box.conf[0])
        x1, y1, x2, y2 = box.xyxy[0].tolist()
        class_name = rice_model.names[cls_id]

        treatment_info = MEDICINE_KNOWLEDGEBASE.get(class_name, {
            "severity": "Unknown",
            "chemical_medicine": "Tricyclazole 75% WP or Mancozeb 75% WP",
            "organic_medicine": "Pseudomonas fluorescens 1% WP",
            "price": "Contact Agricultural Extension Officer",
            "tank_dose": "2g per Liter water",
            "drone_dose": "400g per Acre",
            "steps": ["Consult your local agricultural officer for rice-specific treatment advice."]
        })

        detections.append({
            "class_id":   cls_id,
            "class_name": class_name,
            "confidence": round(conf, 4),
            "treatment":  treatment_info,
            "bbox": {
                "x1": round(x1, 2),
                "y1": round(y1, 2),
                "x2": round(x2, 2),
                "y2": round(y2, 2)
            }
        })

    # Save to user history
    try:
        db = get_db()
        user_id = None
        if current_user:
            user_row = db.cursor().execute(
                "SELECT id FROM users WHERE username = ?", (current_user,)
            ).fetchone()
            if user_row:
                user_id = user_row["id"]

        db.cursor().execute(
            "INSERT INTO predictions (user_id, filename, detections_count, detections_json) VALUES (?, ?, ?, ?)",
            (user_id, file.filename, len(detections), json.dumps(detections))
        )
        db.commit()
        db.close()
    except Exception as err:
        print("❌ DB Save error (rice):", err)

    return JSONResponse({
        "crop":             "Rice",
        "filename":         file.filename,
        "image_width":      image.width,
        "image_height":     image.height,
        "detections_count": len(detections),
        "detections":       detections,
        "saved_to_user":    current_user
    })


# ===========================
# Run Server
# ===========================
if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    is_prod = bool(os.environ.get("RENDER") or os.environ.get("PRODUCTION"))
    uvicorn.run(
        "backend:app",
        host="0.0.0.0" if is_prod else "127.0.0.1",
        port=port,
        reload=not is_prod
    )