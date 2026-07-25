# Intelligent Plant Disease Detection and Classification

A deep learning-based system to detect and classify plant diseases in Cassava, Corn, and Tomato crops using YOLOv8n object detection. Built as a B.Tech final year project.

---

## Team

- Mathan — Model training, backend integration
- Dhanesh — Collaboration & testing
- Guide: Mr. D. Karthikeyan

---

## Problem Statement

Farmers often lack quick, accessible tools to identify plant diseases early, leading to crop loss and reduced yield. This project provides an automated, image-based disease detection system that identifies the disease and highlights the affected region on the leaf.

---

## Dataset

- Source: FieldPlant Dataset v11 (Roboflow, CC BY 4.0) — https://universe.roboflow.com/plant-disease-detection/fieldplant/dataset/11
- Classes: 27 total across 3 crops
  - Cassava (5 classes): Bacterial Blight, Brown Leaf Spot, Healthy, Mosaic, Root Rot
  - Corn (15 classes): Brown Spots, Charcoal, Chlorotic Leaf Spot, Gray Leaf Spot, Healthy, Insect Damage, Mildew, Purple Discoloration, Smut, Streak, Stripe, Violet Decoloration, Yellow Spots, Yellowing, Leaf Blight, Rust Leaf
  - Tomato (7 classes): Brown Spots, Bacterial Wilt, Blight Leaf, Healthy, Leaf Mosaic Virus, Leaf Yellow Virus
- Format: YOLOv8 bounding box annotations (.txt per image)
- Class imbalance handled: Applied bbox-aware data augmentation (flip, rotate, brightness/contrast, hue shift) to balance minority classes to a minimum of 150 images each.

---

## Model

- Architecture: YOLOv8n (nano) — chosen for lightweight size (~6MB) and fast inference, suitable for web deployment
- Framework: Ultralytics YOLO, PyTorch
- Training environment: Google Colab (Tesla T4 GPU)
- Training config:
  - Image size: 640x640
  - Epochs: 60 (early stopping patience: 15)
  - Batch size: 32
  - Optimizer: AdamW (auto-selected)

---

## Results

| Metric | Score |
|---|---|
| mAP50 | (fill after training completes) |
| mAP50-95 | (fill after training completes) |
| Precision | (fill after training completes) |
| Recall | (fill after training completes) |

Training logs, confusion matrix, and loss curves are available in runs/detect/plant_disease_runs/.

---

## Tech Stack

- Model: YOLOv8n (Ultralytics)
- Backend: FastAPI
- Tunneling (dev): ngrok
- Training: Google Colab
- Languages/Libraries: Python, OpenCV, Albumentations, PyTorch

---

## How to Run

1. Clone the repository
   git clone <your-repo-url>
   cd <repo-folder>

2. Install dependencies
   pip install ultralytics fastapi uvicorn opencv-python-headless

3. Run the API
   uvicorn app:app --reload

4. Predict on an image
   POST /predict
   Content-Type: multipart/form-data
   Body: file=<image>

---

## Project Structure

├── dataset/
│   ├── train/images, train/labels
│   ├── valid/images, valid/labels
│   └── data.yaml
├── weights/
│   └── best.pt              (trained model weights)
├── app.py                    (FastAPI backend)
├── train_yolov8n.py           (training script)
├── balance_yolo_dataset.py    (class balancing / augmentation script)
└── README.md

---

## Future Scope

- Deploy as a mobile app for on-field usage
- Add treatment/pesticide recommendations per detected disease
- Expand dataset to cover more crops and regional disease variants

---

## License

This project uses the FieldPlant dataset under CC BY 4.0. Code is for academic use.
