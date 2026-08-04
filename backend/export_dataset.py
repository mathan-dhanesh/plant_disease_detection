import json
import csv
import os
from backend import MEDICINE_KNOWLEDGEBASE

dataset_dir = os.path.join(os.path.dirname(__file__), 'dataset')
os.makedirs(dataset_dir, exist_ok=True)

# 1. Export JSON Dataset
json_path = os.path.join(dataset_dir, 'medicine_dataset.json')
with open(json_path, 'w', encoding='utf-8') as f:
    json.dump(MEDICINE_KNOWLEDGEBASE, f, indent=4, ensure_ascii=False)

# 2. Export CSV Dataset
csv_path = os.path.join(dataset_dir, 'medicine_dataset.csv')
rows = []
for disease_name, info in MEDICINE_KNOWLEDGEBASE.items():
    rows.append({
        'disease_name': disease_name,
        'severity': info.get('severity', ''),
        'chemical_medicine': info.get('chemical_medicine', ''),
        'organic_medicine': info.get('organic_medicine', ''),
        'price': info.get('price', ''),
        'tank_dose': info.get('tank_dose', ''),
        'drone_dose': info.get('drone_dose', ''),
        'steps': ' | '.join(info.get('steps', []))
    })

fieldnames = ['disease_name', 'severity', 'chemical_medicine', 'organic_medicine', 'price', 'tank_dose', 'drone_dose', 'steps']
with open(csv_path, 'w', newline='', encoding='utf-8') as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

print("✅ Dataset exported successfully to dataset/medicine_dataset.json and dataset/medicine_dataset.csv")
