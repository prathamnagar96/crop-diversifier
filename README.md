# KrishiKavach — Vidarbha crop advisory

KrishiKavach is a farmer-facing Marathi, Hindi, and English app backed by the
Vidarbha crop-diversification models. It includes the crop-planning screens,
crop guides, harvest feedback, Krishi Mitra chat, and post-sowing dry-spell and
soil-water monitoring.

## Project layout

```text
Krishi-Kavach/                                      Web app and HTTP API
  server.py                                          The single production server
  static/                                            Frontend (HTML, CSS, JavaScript)
  data/                                              Local feedback storage
AI-Powered-Crop-Diversification-Recommender-.../    Research and ML runtime
  integration/                                       Crop-plan decision layer
  inference/                                         Model inference and data access
  models/                                            Trained model artifacts
  data/processed/                                    Runtime climate and crop tables
  preprocessing/                                     Data-source refresh and builders
```

The production server serves both the frontend and `/api/*` from one origin.
The separate Streamlit app in the ML project remains available for research;
it is not a second production backend.

## Run locally

From this directory:

```powershell
python -m pip install -r requirements-web.txt
python Krishi-Kavach/server.py
```

Open <http://127.0.0.1:8000>. The API health check is `/api/health`.

To run the ML tests:

```powershell
python -m pytest AI-Powered-Crop-Diversification-Recommender-for-El-Ni-o-Prone-Vidarbha/tests -q
```

## Deploy on Render

Connect the repository to Render and create a Blueprint from the root
`render.yaml`. It creates one Python web service; the build installs only the
runtime dependencies, and the same service serves the frontend and API. Do not
set a separate Vercel project or a frontend API URL.

The service needs the model artifacts and processed tables in the ML project.
The Render health check returns unavailable if required model/data files are
missing.

### Weather freshness

Render enables `WEATHER_AUTO_REFRESH`. The service incrementally fetches
recent NASA POWER daily data and atomically updates the operational weather
table at startup and once per day. The full NASA point-CSV archive and the
Model 3 raw research snapshot remain local and are excluded by `.gitignore`;
the deployed service needs only the processed runtime tables, model artifacts,
and the small `points.json` coordinate list. Refresh happens in the background
and does not rebuild or upload the historical archive. `/api/health` reports
the latest refresh attempt, success, and any error.
Failed or missing NASA values are not treated as valid rainfall.

NASA POWER is a delayed reanalysis product, not a live weather station or
official forecast. The advisory screens show the data cut-off date, and results
must not be described as real-time observations. During a Render free-service
spin-down, refresh runs again when the service wakes.

The ML crop plan is for the Vidarbha Kharif planning window (June–July) only.
In-season monitoring is paused when the newest valid weather data is more than
14 days old; the API reports the cutoff date and requires a successful refresh
before resuming current advisories.

### Feedback persistence

Render's free web service has an ephemeral filesystem, so feedback stored in
`Krishi-Kavach/data/feedback.json` is lost when the service restarts or
redeploys. For durable feedback, use a paid Render service with a persistent
disk and set `KRISHI_DATA_DIR` to that disk's mount path.

## Advisory limitations

The ML system is a research prototype based on district-level historical
statistics. Model estimates, MSP baselines, and weather inputs are uncertain;
recommendations are not guarantees. Farmers should confirm decisions with
their local Krishi Vigyan Kendra or agriculture extension officer.
