import io
import os
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse, FileResponse
from PIL import Image
from ultralytics import YOLO
import uvicorn

# ===========================
# Project Paths
# ===========================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODEL_PATH = os.path.join(BASE_DIR, "checkpoints", "best.pt")
HTML_PATH = os.path.join(BASE_DIR, "templates", "leafscout.html")
MANIFEST_PATH = os.path.join(BASE_DIR, "static", "manifest.json")
SW_PATH = os.path.join(BASE_DIR, "static", "service-worker.js")

CONF_THRESHOLD = 0.35

# ===========================
# Load YOLO Model
# ===========================
print("Loading YOLO model...")
model = YOLO(MODEL_PATH)
print("✅ Model Loaded Successfully!")

# ===========================
# FastAPI App
# ===========================
app = FastAPI(title="LeafScout API")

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
        return FileResponse(
            MANIFEST_PATH,
            media_type="application/json"
        )
    return JSONResponse(
        {"error": "manifest.json not found"},
        status_code=404
    )

# ===========================
# Service Worker
# ===========================
@app.get("/service-worker.js")
def service_worker():
    if os.path.exists(SW_PATH):
        return FileResponse(
            SW_PATH,
            media_type="application/javascript"
        )
    return JSONResponse(
        {"error": "service-worker.js not found"},
        status_code=404
    )

MEDICINE_KNOWLEDGEBASE = {
    "Cassava Bacterial Blight": {
        "severity": "High",
        "chemical_medicine": "Copper Oxychloride 50% WP",
        "organic_medicine": "Neem Oil 10,000 PPM + Pseudomonas fluorescens",
        "price": "₹320 / kg",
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
        "price": "₹260 / kg",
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
        "price": "₹280 / 100ml",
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
        "price": "₹410 / kg",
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
        "price": "₹650 / Liter",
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
        "price": "₹180 / kg",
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
        "price": "₹260 / kg",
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
        "price": "₹900 / Liter",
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
        "price": "₹1200 / 100ml",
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
        "price": "₹410 / kg",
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
        "price": "₹35 / kg",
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
        "price": "₹650 / Liter",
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
        "price": "₹280 / 100ml",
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
        "price": "₹340 / Liter",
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
        "price": "₹120 / kg",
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
        "price": "₹260 / kg",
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
        "price": "₹28 / kg",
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
        "price": "₹260 / kg",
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
        "price": "₹650 / Liter",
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
        "price": "₹380 / kg",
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
        "price": "₹320 / kg",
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
        "price": "₹410 / kg",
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
        "price": "₹280 / 100ml",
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
        "price": "₹360 / 100g",
        "tank_dose": "0.5g per Liter water",
        "drone_dose": "100g per Acre",
        "steps": [
            "Whitefly vector control is essential: spray Thiamethoxam 25% WG.",
            "Install yellow sticky traps (20 traps/acre) at canopy height.",
            "Use reflective mulch to deter whiteflies during early seedling stage."
        ]
    }
}

# ===========================
# Get Class Names
# ===========================
@app.get("/classes")
def get_classes():
    return {
        "classes": list(model.names.values())
    }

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
async def predict(file: UploadFile = File(...)):

    if not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=400,
            detail="Uploaded file must be an image."
        )

    contents = await file.read()

    try:
        image = Image.open(io.BytesIO(contents)).convert("RGB")
    except:
        raise HTTPException(
            status_code=400,
            detail="Invalid image."
        )

    results = model.predict(
        image,
        conf=CONF_THRESHOLD,
        verbose=False
    )

    result = results[0]

    detections = []

    for box in result.boxes:

        cls_id = int(box.cls[0])
        conf = float(box.conf[0])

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

            "class_id": cls_id,

            "class_name": class_name,

            "confidence": round(conf, 4),

            "treatment": treatment_info,

            "bbox": {
                "x1": round(x1, 2),
                "y1": round(y1, 2),
                "x2": round(x2, 2),
                "y2": round(y2, 2)
            }

        })

    return JSONResponse({

        "filename": file.filename,

        "image_width": image.width,

        "image_height": image.height,

        "detections_count": len(detections),

        "detections": detections

    })

# ===========================
# Run Server
# ===========================
if __name__ == "__main__":
    uvicorn.run(
        "backend:app",
        host="127.0.0.1",
        port=8000,
        reload=True
    )