# Model 01: Assigned Baseline (Random Forest Crop Classifier)

### 1. Overview (What is this?)
This folder contains the assigned traditional machine learning baseline: a standard multi-class Random Forest classifier. It takes static seasonal averages and soil chemicals to predict a single crop label.

### 2. Purpose in the Project (Why is it here?)
This model serves as the **experimental benchmark / control group**. We build it to formally evaluate the assigned standard against real-world El Niño conditions, proving why static single-crop classification fails in rainfed, drought-prone agriculture.

### 3. Model Specifications
* **Model Type:** Multi-Class Supervised Classification (`RandomForestClassifier`)
* **Features ($X$):** Static Soil N, P, K, pH, average Kharif temperature, and annual rainfall scalar.
* **Target ($y$):** Historical single crop grown in that district (`Cotton`, `Soybean`, `Sorghum`, etc.).
* **Core Limitation:** It assumes crops are mutually exclusive and cannot evaluate intercropping combinations (e.g., Soybean + Pigeonpea). It also treats total rainfall as a single number, hiding damaging mid-season dry spells.

### 4. Inside the `dataset/` Subfolder
* **`extract_baseline_data.py`:** Reads historical district crop statistics and combines them with static district weather averages from `master_crop_climate_vidarbha.csv` to create a tabular training matrix.
* **`baseline_crop_features.csv`:** The extracted, ready-to-train tabular CSV file.
