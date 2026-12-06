# BusKothay 🚌

**Live Dhaka local bus tracking, crowdsourced from riders' phones. No bus hardware, no driver app, no operator deal.**

> Status: in development, final-year CSE project. Pilot covers 3 Dhaka routes.

When a rider with the app boards a bus, the app detects the ride on the device, matches the GPS trace to a known route and shares an anonymous position. Everyone else on that route sees live buses and an arrival estimate for their stop.

---

## Table of contents

- [Why BusKothay](#why-buskothay)
- [Features](#features)
- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [API overview](#api-overview)
- [Evaluation](#evaluation)
- [Privacy](#privacy)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## Why BusKothay

Dhaka's local buses have no public timetable and many informal stops. Existing tracking systems need a GPS device or a driver app in every bus, so they only cover fleets whose operators cooperate.

BusKothay uses the one thing every bus already has: passengers with smartphones.

## Features

**Rider app (Android)**
- Live buses on a map for a chosen route
- Arrival estimate at any stop, refreshed every 10 to 15 s
- Automatic bus-ride detection in the background, no button needed
- One-tap pause; a visible notification whenever sharing is on
- Bangla and English interface

**Server**
- WebSocket ingest with validation and per-device rate limits
- Route matching with OSRM (hidden Markov model map matching)
- Rider fusion: several riders on one bus become one virtual bus
- Fake-report filter: impossible speed, jumps, off-route, mock location
- Arrival estimates: distance/speed baseline plus a learned per-segment model

**Admin web**
- Route and stop editor on a map
- Live data-quality dashboard

**Simulator**
- Replays recorded trips as virtual riders for demos and load tests

## How it works

```
 Rider phone ──pings (rides only)──▶ 1. Ingest & validate
 (ride detection                         │
  on device)                             ▼
                                     2. Route matching (OSRM)
                                         │
                                         ▼
                                     3. Rider fusion
                                         │
                                         ▼
 PostgreSQL + PostGIS ─────────────▶ 4. Arrival estimate
 (routes, stops, trips,                  │
  segment travel times)                  ▼
          ▲                          Redis (live buses, pub/sub per route)
          │                              │
     Admin web                           ▼ WebSocket
                                     Viewer phones
```

1. **Ride detection (phone):** speed pattern, stops that line up with bus stops, Android activity recognition and distance to known routes decide whether the phone is on a bus. Raw sensor data never leaves the device.
2. **Route matching:** OSRM snaps the noisy trace to roads; the route and direction with the best overlap win. Shared corridors stay ambiguous until the routes split.
3. **Rider fusion:** riders on the same route and direction, within about 50 m and moving at similar speed for 60 s, are merged. The bus position is the median of its riders.
4. **Arrival estimate:** remaining distance over recent speed as the baseline; per-segment travel times by hour of day, blended with live speed, as the improved model.

Full design: [`docs/PRD.md`](docs/PRD.md)

## Tech stack

| Layer | Technology |
| --- | --- |
| Rider app | Kotlin, Jetpack Compose, MapLibre, Fused Location Provider, Activity Recognition API, TensorFlow Lite |
| API and real time | Python, FastAPI, WebSockets |
| Live state | Redis (pub/sub per route) |
| Database | PostgreSQL + PostGIS |
| Map matching | OSRM on a Bangladesh OpenStreetMap extract |
| ML | scikit-learn, LightGBM, TensorFlow Lite |
| Admin web | React, MapLibre |
| Deployment | Docker Compose |

## Repository structure

```
buskothay/
├── android/        # Kotlin rider app
├── server/         # FastAPI app, WebSocket endpoints, workers
│   ├── app/
│   ├── workers/    # matching, fusion, eta
│   └── tests/
├── admin/          # React + MapLibre admin web
├── ml/             # training scripts and notebooks (ride detection, ETA)
├── simulator/      # trace replay and load testing
├── infra/          # docker-compose.yml, OSRM setup
├── data/
│   ├── routes/     # pilot routes and stops (GeoJSON)
│   └── traces/     # anonymised sample trips
└── docs/           # PRD, architecture, evaluation results
```

## Getting started

### Prerequisites

- Docker and Docker Compose
- Python 3.11+
- Node.js 20+
- Android Studio (latest stable), Android 8.0+ test phone

### 1. Clone and configure

```bash
git clone https://github.com/MdBellalHosen/BusKothay.git
cd BusKothay
cp .env.example .env   # set DB password, JWT secret, etc.
```

### 2. Prepare the OSRM map data (one time)

```bash
cd infra/osrm
wget https://download.geofabrik.de/asia/bangladesh-latest.osm.pbf
docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-extract -p /opt/car.lua /data/bangladesh-latest.osm.pbf
docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-partition /data/bangladesh-latest.osrm
docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-customize /data/bangladesh-latest.osrm
cd ../..
```

### 3. Start the backend

```bash
docker compose -f infra/docker-compose.yml up -d
docker compose -f infra/docker-compose.yml exec api python -m app.scripts.load_routes data/routes/
```

API docs: http://localhost:8000/docs

### 4. Run the simulator (no real riders needed)

```bash
cd simulator
pip install -r requirements.txt
python -m replay --traces ../data/traces/sample --riders 50 --speedup 4
```

### 5. Run the admin web

```bash
cd admin
npm install
npm run dev
```

### 6. Run the rider app

Open `android/` in Android Studio, add your server address to `local.properties`:

```properties
API_BASE_URL=http://<your-machine-ip>:8000
```

Then run on a phone or emulator.

## API overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| WS | `/ws/ingest` | Rider phones send position pings during a ride |
| WS | `/ws/routes/{route_id}` | Viewers receive live buses for a route |
| GET | `/routes` | List routes |
| GET | `/routes/{route_id}/stops` | Stops on a route, in order |
| GET | `/stops/{stop_id}/eta` | Arrival estimates at a stop |

Example ping:

```json
{
  "device_id": "d-7f3a91",
  "ts": "2027-02-10T08:15:22Z",
  "lat": 23.8069,
  "lon": 90.3687,
  "speed_mps": 4.2,
  "accuracy_m": 9,
  "bearing": 172
}
```

## Evaluation

Every component is measured against ground truth from labelled test trips and compared with a simple baseline.

| Metric | Target |
| --- | --- |
| Ride detection accuracy | ≥ 90% |
| Route matching accuracy | ≥ 90% |
| Bus position error | median < 100 m |
| Arrival estimate error | median < 3 min (arrivals within 20 min) |
| Phone-to-map delay | < 5 s |
| Battery while sharing | < 5% per hour |

Results will be published in [`docs/evaluation.md`](docs/evaluation.md).

## Privacy

- Viewing needs no account.
- Contributors get a random device ID that rotates daily; no name or phone number is stored.
- Only bus rides are shared, and the first and last 200 m of each ride are trimmed.
- Raw pings are deleted after 30 days; only per-segment travel times are kept.

## Roadmap

- [ ] Labelled trip collection on 3 pilot routes
- [ ] Backend core: ingest, PostGIS, Redis, WebSocket
- [ ] Rider app MVP with rule-based ride detection
- [ ] Route matching and rider fusion
- [ ] Trace simulator and load test
- [ ] MVP demo (end of week 9)
- [ ] Learned arrival-estimate model
- [ ] 2-week live pilot
- [ ] Evaluation report and demo video

## Contributing

Issues and pull requests are welcome. Please open an issue before starting a large change.

## License

MIT. See [`LICENSE`](LICENSE).

---

Made in Dhaka by Allen Ahmed ([@MdBellalHosen](https://github.com/MdBellalHosen)).
