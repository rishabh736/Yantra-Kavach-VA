# Yantra Kavach Backend

Python FastAPI backend for the Yantra Kavach dashboard and ESP32 telemetry.

## Included
- `app/main.py` — API, SQLAlchemy models, demo seed data and telemetry ingestion.
- SQLite database is created automatically at `data/yantrakavach.db`.
- `YK-MOTOR-001` is added even if the database already contains demo machines.
- Simulator is **off by default** so it does not overwrite live sensor data.
- ESP32 JSON fields are preserved in each machine's `readings` object (`readings_json`).

## Windows setup (PowerShell)
Run these commands from the extracted folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

Open `http://localhost:8080/docs` for Swagger and `http://localhost:8080/health` for health check.

If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal and activate again.

## Demo login
All three seeded demo accounts use the password configured by `DEMO_PASSWORD` (default `demo123`):
- `admin@yantrakavach.in`
- `manager@yantrakavach.in`
- `operator@yantrakavach.in`

Change `JWT_SECRET` and `DEMO_PASSWORD` before using this outside local development.

## Register an ESP32 device
1. In Postman, send `POST http://localhost:8080/api/auth/login` with JSON:
   `{"email":"admin@yantrakavach.in","password":"demo123"}`
2. Copy `token` from response.
3. Send `POST http://localhost:8080/api/devices` with `Authorization: Bearer <token>` and JSON:
   `{"deviceId":"ESP32-YK-001","machineId":"YK-MOTOR-001","label":"Motor sensor node"}`
4. Copy the returned `apiKey`. It is shown only once. Store it in ESP32 firmware, not in the React frontend.

## Send telemetry from Postman
- Method: `POST`
- URL: `http://localhost:8080/api/ingest/readings`
- Header: `X-Device-Key: <apiKey>`
- Header: `Content-Type: application/json`
- Body (raw JSON):

```json
{
  "machine_id": "YK-MOTOR-001",
  "temperature_raw": 1850,
  "sound_analog": 1250,
  "sound_digital": 1,
  "vibration": 9.81,
  "voltage": 230.5,
  "current": 2.15,
  "power": 450.0,
  "energy": 1.25,
  "frequency": 50.0
}
```

The device's provisioned machine assignment controls where data is stored; the `machine_id` in the payload does not override it. A successful response includes `accepted: true`.

Check stored readings with `GET http://localhost:8080/api/machines/YK-MOTOR-001`. All payload fields are preserved in its `readings` object. `temperature_raw` is not converted to Celsius; calibrate the sensor before using it as a °C value. Likewise, confirm vibration units before applying mm/s thresholds.

## Frontend
For a Vite frontend, set its `.env` file to:

```env
VITE_API_URL=http://localhost:8080
```

The backend CORS defaults allow `localhost:5173` and `127.0.0.1:5173`.

## Notes
- This ZIP is a complete backend starter folder, not a replacement for your existing frontend.
- Back up any existing SQLite database before replacing or merging backend files.
- `Base.metadata.create_all()` creates missing tables but does not migrate existing table schemas.
