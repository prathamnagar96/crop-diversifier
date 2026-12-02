# Model 04: Dynamic Soil Moisture Surrogate Emulator

### 1. Overview (What is this?)
A fast neural surrogate that tracks daily water content in the soil root-zone. It estimates how much water remains in Vidarbha's deep black clay soils (vertisols) after accounting for daily rain, crop water uptake, and evaporation.

### 2. Purpose in the Project (Why is it here?)
Running complex differential equations for soil physics is computationally slow. This model replaces numerical hydrology routines with microsecond machine learning predictions, powering the real-time advisory engine to alert farmers before soil water drops below the permanent wilting point.

### 3. Model Specifications
* **Model Type:** Physics-Informed Regression (Multi-Layer Perceptron / MLP)
* **Features ($X_t$):** Current volumetric soil water ($\theta_t$), daily rainfall ($P_t$), reference evapotranspiration ($ET_0$), soil clay % and bulk density, crop root depth ($Z_r$), and dynamic crop coefficient ($K_c$).
* **Target ($\hat{y}_{t+1}$):** Next-day available root-zone soil water content ($\theta_{t+1}$).

### 4. Inside the `dataset/` Subfolder
* **`extract_soil_water_balance.py`:** Calculates daily Penman-Monteith $ET_0$ from NASA POWER data and runs a calibrated 1D FAO-56 bucket hydrology balance over historical records to generate ground-truth training states.
* **`vidarbha_soil_properties.csv`:** Regional vertisol parameters (Field Capacity, Wilting Point, Bulk Density) queried from SoilGrids / NBSS&LUP.
* **`synthetic_soil_water_balance.csv`:** The compiled dataset containing daily transitions ($X_t \to \theta_{t+1}$) across Vidarbha districts.
