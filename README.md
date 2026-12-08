# BusKothay 🚌

**Live Dhaka local bus tracking, crowdsourced from riders' phones. No bus hardware, no driver app, no operator deal.**

> Status: in development, final-year CSE project. Backend, simulator, Android rider app and admin web are working; next is the pilot on 3 Dhaka routes.

When a rider with the app boards a bus, the app detects the ride on the device, matches the GPS trace to a known route and shares an anonymous position. Everyone else on that route sees live buses and an arrival estimate for their stop.

---

## Table of contents

- [Why BusKothay](#why-buskothay)
- [Features](#features)
- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Adding every Dhaka bus](#adding-every-dhaka-bus)
- [Simulator and evaluation](#simulator-and-evaluation)
- [API overview](#api-overview)
- [Privacy](#privacy)
- [Runs for free](#runs-for-free)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## Why BusKothay

Dhaka's local buses have no public timetable and many informal stops. Existing tracking systems need a GPS device or a driver app in every bus, so they only cover fleets whose operators cooperate.

BusKothay uses the one thing every bus already has: passengers with smartphones.

## Features

**Server (working)**
- WebSocket and HTTP ingest with validation: mock locations, impossible jumps, bad accuracy, rate limits
- Route matching: which route and which direction a phone is riding, with "route A or B" while routes share a road
- Built for hundreds of routes: bus company names (Bangla and English), forgiving search (Ramjan = Romjan = Ramzan = রমজান), a spatial index so matching stays fast
- "Which bus are you on?": a rider's answer tells apart companies that share the same road
- "When will it reach me?": arrival time of each bus at *your* place, not just at a stop, and a list of buses near you
- Rider fusion: several riders on one bus become one bus; trust-weighted median position
- Arrival estimates: distance/speed baseline plus a learned per-segment, per-hour model
- Live updates to viewers over WebSocket; optional Redis fan-out
- Anonymised trip storage with trimmed ends and 30-day retention

**Simulator (working)**
- Synthetic buses, riders and fake devices on the sample routes
- Replays synthetic or recorded trips into a running server for demos
- Offline evaluation against ground truth ([results](docs/evaluation.md))

**Website (working, at `/`)**
- The rider app in any browser: find your bus by name, see where it is and when it reaches you, buses near you, arrival times at a stop, ride sharing while the page is open
- Installable on a phone (Add to Home screen) and opens like an app; Bangla and English

**Rider app (Android, working)**
- Live buses on a map (free OpenStreetMap tiles), route and stop picker, arrival times at your stop
- Automatic bus-ride detection on the phone (rules plus a small classifier); position is shared only while riding
- One-tap pause from the app or the notification; daily random device ID
- Bangla and English, following the phone's language
- **Record trips** screen for the pilot: label how you travel, tap at every bus stop, upload or share the file

**Admin web (working, at `/admin`)**
- Live dashboard: every bus on one map, pings accepted and dropped by reason, labelled trips to download
- Route and stop editor: drag line points and stops, add and remove them, snap a route to real roads, save with validation
- Bus company names and other spellings per route; **Make route** turns a rider's recorded bus ride into a new route

**Route tools (working)**
- Bulk import: bus companies and their stops from two CSV files ([guide](data/import/README.md))
- Snap every imported route to real roads in one command (free OSRM demo server)

## How it works

```
 Rider phone ──pings (rides only)──▶ 1. Ingest & validate
 (ride detection                         │
  on device)                             ▼
                                     2. Route matching
                                         │
                                         ▼
                                     3. Rider fusion
                                         │
                                         ▼
 Routes (GeoJSON) + learned ───────▶ 4. Arrival estimate
 segment travel times                    │
                                         ▼
                                     Live buses per route (memory, optional Redis)
                                         │
                                         ▼ WebSocket
                                     Viewer phones
```

1. **Ride detection (phone):** speed pattern, stops that line up with bus stops, Android activity recognition and distance to known routes decide whether the phone is on a bus. Raw sensor data never leaves the device.
2. **Route matching (server):** every route is a known line, so each phone keeps one hypothesis per route and direction. Distance from the line scores *where* (capped, so one GPS outlier cannot decide); an isotonic fit of the positions along the route scores *which way*. A route is confirmed only after it leads clearly for several fixes and the phone has moved 100 m along it. This is route-constrained hidden Markov map matching and needs no external routing engine.
3. **Rider fusion (server):** riders on the same route and direction within about 50 m and at similar speed join one bus; buses that stay together for 60 s are merged. The bus position is the trust-weighted median of its riders.
4. **Arrival estimate (server):** remaining distance over the bus's recent average speed as the baseline; per-200 m segment pace by hour of day, learned from past trips and blended with live speed, as the improved model.

Full design: [`docs/PRD.md`](docs/PRD.md)

## Tech stack

| Layer | Technology |
| --- | --- |
| Server core (matching, fusion, arrival) | Pure Python 3.11+, no third-party packages |
| API and real time | FastAPI, Uvicorn, WebSockets |
| Live fan-out (optional) | Redis pub/sub |
| Routes | GeoJSON files in `data/routes` (OpenStreetMap-friendly) |
| Trip storage | JSON Lines files, 30-day retention |
| Rider app | Kotlin, Jetpack Compose, MapLibre with free OpenFreeMap tiles, OkHttp, Google Play location services |
| Admin web | Plain HTML and JavaScript served by the API, MapLibre GL JS, OpenFreeMap tiles |
| Deployment | Docker Compose, or plain Python |
| CI | GitHub Actions |

## Repository structure

```
buskothay/
├── server/
│   ├── buskothay/          # server package
│   │   ├── geo.py          # projection and distance helpers
│   │   ├── routes.py       # routes, bus companies, stops, spatial index
│   │   ├── search.py       # forgiving bus and stop name search
│   │   ├── route_draft.py  # route files from stop lists and recorded rides
│   │   ├── validation.py   # drops broken, spoofed and impossible pings
│   │   ├── matching.py     # which route and direction a phone is on
│   │   ├── fusion.py       # riders -> buses
│   │   ├── eta.py          # arrival estimates and the learned segment model
│   │   ├── trips.py        # anonymised trip storage
│   │   ├── pipeline.py     # ties the steps together
│   │   └── api/            # FastAPI app, live fan-out, admin web (static/)
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
├── simulator/              # synthetic trips, replay, evaluation
├── tools/                  # import_routes.py (CSV -> routes), snap_routes.py (follow real roads)
├── data/
│   ├── routes/             # 182 Dhaka bus routes (GeoJSON), one file per route
│   ├── sample-routes/      # 3 demo routes for tests, simulator and evaluation
│   ├── import/             # stop list and bus list (CSV) for bulk import
│   └── traces/sample/      # sample trips for replay
├── infra/                  # docker-compose.yml
├── docs/                   # PRD and evaluation results
├── android/                # Kotlin rider app
│   └── app/src/main/java/bd/buskothay/app/
│       ├── data/           # API client, JSON, settings
│       ├── ride/           # on-phone ride detection
│       ├── service/        # foreground sharing service, ping sender
│       └── ui/             # Compose screens and the map
```

`data/routes` holds **182 Dhaka local bus routes** (about 150 bus companies, with Bangla names, service type and hours where known). Their lines go straight from stop to stop: run `python -m tools.snap_routes` once on a computer with internet to make them follow the real roads. `data/sample-routes` keeps 3 small demo routes that the tests, simulator and evaluation use.

## Getting started

### Option A: plain Python (no Docker)

Prerequisite: Python 3.11 or newer.

```bash
git clone https://github.com/MdBellalHosen/BusKothay.git
cd BusKothay
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r server/requirements-dev.txt

cd server
pytest                              # run the tests
uvicorn buskothay.api.main:app --reload --host 0.0.0.0
```

Open http://localhost:8000 for the website (the rider app), http://localhost:8000/status for a live status page and http://localhost:8000/docs for the interactive API. `--host 0.0.0.0` lets a phone on the same Wi-Fi reach the server.

### Option B: Docker Compose

```bash
docker compose -f infra/docker-compose.yml up -d --build
```

This starts the API on port 8000 and Redis.

### Website on your computer and phone

The server's home page **is** the rider app as a website (a PWA).

- **Computer:** start the server and open **http://localhost:8000**. Run the simulator to see buses move.
- **Phone, viewing only:** phone and computer on the same Wi-Fi, open `http://<computer IP>:8000` (find the IP with `ipconfig` on Windows).
- **Phone, with ride sharing and "Add to Home screen":** browsers allow location and installing only on **https**. Get a free https link with a Cloudflare quick tunnel (no account needed):

  ```bash
  winget install --id Cloudflare.cloudflared     # once, on Windows
  cloudflared tunnel --url http://localhost:8000
  ```

  It prints a link like `https://something.trycloudflare.com`. Open it on the phone, then **⋮ → Add to Home screen** (Android Chrome; or *Install app*) or **Share → Add to Home Screen** (iPhone Safari). BusKothay now opens from the home screen like an app. The link changes every time you start the tunnel.

In a browser, sharing works only while the page is open (the page keeps the screen awake). For sharing in the background, use the Android app.

### Try the Android app

1. **Get the APK.** Every pull request and every push to `main` builds one for free on GitHub Actions: open the repository's **Actions** tab, pick the latest **CI** run, and download **buskothay-debug-apk** under *Artifacts* (you must be signed in to GitHub). Unzip it and install `app-debug.apk` on the phone (allow installing unknown apps). Or open the `android` folder in Android Studio and press Run.
2. **Point the app at your server.** Tap the gear icon and enter the server address:
   - Android emulator: `http://10.0.2.2:8000` (the default)
   - Phone on the same Wi-Fi as your laptop: `http://<laptop IP>:8000`
   - Anywhere: a free Cloudflare quick tunnel URL (see [Runs for free](#runs-for-free))
3. **See buses without riding.** Run `python -m simulator.replay --url http://localhost:8000` and simulated buses appear on all Dhaka routes within a minute or two (add `--only ramjan` for just one bus company).

Each CI build is signed with a new debug key, so uninstall the old app before installing a newer APK.

### Admin web

Open **http://localhost:8000/admin**. The *Live* tab shows every bus and the data-quality counters. The *Routes* tab edits the route files in `data/routes`:

- **Move**: drag line points and stops · **Add point**: extend the line · **Insert point**: click near the line · **Add stop** · **Delete**
- **Snap to roads**: replaces the straight sample lines with the real road between the stops, using the free [OSRM demo server](https://project-osrm.org) (fine for occasional admin use)
- **Save** checks the route (every stop within 80 m of the line, unique stop IDs) and the server reloads it at once. Live buses restart; the learned arrival model is kept.

Saving needs the admin token. Set `ADMIN_TOKEN` (see `.env.example`); if you do not, the server prints a random one when it starts. Paste it into the box at the top of the admin page.

### Configuration

All settings are optional; see [`.env.example`](.env.example). With Option A, copy it to `.env` and run `uvicorn buskothay.api.main:app --env-file ../.env`.

## Adding every Dhaka bus

BusKothay works the same way for every bus: pick a bus by name (say *Ramjan Paribahan*), press **Where is it? When will it reach me?**, and the website shows where its buses are and how many minutes until one reaches you, worked out from the phones of passengers on board. **📍 Near me** lists every bus that passes within 600 m of you, soonest first.

The server needs each bus's **name and stops in order**. The repository ships 182 routes (`data/import/buses.csv`, imported into `data/routes`); Dhaka has about 388, so more can be added with the same tools:

1. **Bulk import:** write the bus companies and their stops in `data/import/buses.csv`, run `python -m tools.import_routes --buses data/import/buses.csv`, then `python -m tools.snap_routes` to follow the real roads. About 300 Dhaka bus stops with real coordinates from OpenStreetMap are included, so for most buses you only type the stop names. Step-by-step guide: [`data/import/README.md`](data/import/README.md).
2. **Admin web:** add or fix one route by hand, including its company name and other spellings.
3. **Riders map routes:** record a bus ride in the app with the company name; the admin presses **Make route**.

Many companies drive the same roads (Mirpur Road, Pragati Sarani), and GPS alone cannot tell which company's bus a phone is on until the routes split. So the website asks sharers **Which bus are you on?** That answer is a strong hint to route matching; the GPS can still overrule a wrong answer within a few fixes. Without it, a rider on a shared road is shown only once the routes split.

## Simulator and evaluation

Run from the repository root.

```bash
# Measure the pipeline against ground truth on synthetic trips
python -m simulator.evaluate
python -m simulator.evaluate --out docs/evaluation.md

# Live demo with zero real riders: simulated passengers on all 182 Dhaka routes
python -m simulator.replay --url http://localhost:8000
# Every route has a bus every ~15 min each way, already spread along the road (about 1,700 on the map, 130 pings/s).
# ...or just a few bus companies: Ramjan and Bikash only
python -m simulator.replay --url http://localhost:8000 --only ramjan,bikash   # a bus every ~6 min
# --hints 0.8: share of simulated riders who pick their bus ("Which bus are you on?")

# Replay recorded trips (JSON Lines, one ping per line)
python -m simulator.replay --traces data/traces/sample

# Evaluate on labelled trips recorded with the app (uploaded ones land in data/runtime/labelled)
python -m simulator.labelled_eval data/runtime/labelled
python -m simulator.labelled_eval --synthetic      # demo on generated trips
```

### Ride detection v2

The phone first applies simple rules (vehicle speed, near a bus route, for 2 minutes and 300 m), then asks a small classifier whether the last few minutes *moved like a bus*: how often it stopped, whether the stops were at bus stops, how speed changed. Eight features, logistic regression, about 1 KB of weights in `ml/ride_model.json`; the app and the server compute identical features (checked by `ml/test_vectors.json`).

```bash
pip install -r ml/requirements.txt
python -m ml.train_ride_classifier                         # train on synthetic trips (current model)
python -m ml.train_ride_classifier data/runtime/labelled   # retrain on real labelled trips
```

The shipped model is trained on **synthetic** trips. Retrain it on the pilot's labelled trips before reporting results; the script writes the model into the app's assets, so the next build uses it.

### Labelled trips for the pilot

In the app, tap **Record trips**, choose how you are travelling (bus, rickshaw, CNG, car, motorbike, walking) and, for a bus, the route. During a bus ride tap **Bus at a stop** each time the bus stops at a bus stop; those taps are the ground truth for arrival times. Finish, then **Upload** (sends the file to your server) or **Share** (send it any other way). `simulator.labelled_eval` then reports ride detection per travel mode, route matching and arrival errors on the real trips, as the PRD's evaluation plan asks.

Latest synthetic results: [`docs/evaluation.md`](docs/evaluation.md). They prove the pipeline works end to end; the real evaluation uses trips recorded during the pilot.

## API overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Website: the rider app as an installable PWA |
| GET | `/status` | Status page for people, refreshes every 5 s |
| GET | `/ride-model` | Ride detection v2 weights (used by the website) |
| GET | `/health` | Liveness check |
| GET | `/routes` | List routes, with bus company names |
| GET | `/search?q=ramjan` | Find buses by company, route or stop name; forgiving spelling, Bangla works |
| GET | `/near?lat=..&lon=..&radius_m=500` | Buses that pass near a place, with arrival times there |
| GET | `/routes/{route_id}/eta-to?lat=..&lon=..` | Where a route's buses are and when each reaches a place |
| GET | `/network` | Every route's line and stops in one download (ride detection) |
| GET | `/routes/{route_id}` | Route line and stops for both directions |
| GET | `/routes/{route_id}/stops?direction=0` | Stops on a route, in order |
| GET | `/routes/{route_id}/buses` | Live buses on a route |
| GET | `/stops` | All stops and the routes that serve them |
| GET | `/stops/{stop_id}/eta` | Arrival estimates at a stop |
| POST | `/pings` | Pings over HTTP (one object or a list of up to 50) |
| GET | `/admin` | Admin web: live dashboard and route editor |
| GET | `/admin/stats` | Counters for the data-quality dashboard |
| GET | `/admin/routes/{route_id}/geojson` | A route file, for editing |
| GET | `/admin/labelled-trips/{id}/route-draft` | A new route drawn from a recorded bus ride |
| PUT / POST / DELETE | `/admin/routes[/{route_id}]` | Save, create or delete a route (header `X-Admin-Token`) |
| POST | `/labelled-trips` | Upload a trip recorded with the app (JSON Lines) |
| GET | `/labelled-trips` | List uploaded labelled trips |
| GET | `/labelled-trips/{id}` | Download one labelled trip |
| WS | `/ws/ingest` | Rider phones send pings; one acknowledgement per message |
| WS | `/ws/routes/{route_id}` | Viewers get a snapshot, then live updates every 2 s |

Example ping (`ts` may be ISO-8601 with a timezone, unix seconds or unix milliseconds):

```json
{
  "device_id": "d-7f3a91",
  "ts": "2027-02-10T02:15:22Z",
  "lat": 23.8069,
  "lon": 90.3687,
  "accuracy_m": 9,
  "speed_mps": 4.2,
  "is_mock": false,
  "route_id": "A"
}
```

`route_id` is optional: the bus the rider says they are on.

Acknowledgement:

```json
{"ok": true, "on_route": true, "route_id": "A", "direction": 0, "confirmed": true}
```

A rejected ping comes back as `{"ok": false, "reason": "jump"}`; other reasons are `mock_location`, `outside_area`, `low_accuracy`, `too_fast`, `future_timestamp`, `stale_timestamp`, `rate_limited`, `out_of_order` and `bad_format`.

## Privacy

- Viewing needs no account.
- The server treats `device_id` as an opaque random string, which the app will rotate daily. No name or phone number is ever sent.
- Only bus rides are shared, and stored trips have their first and last 200 m cut off.
- Stored trips get a fresh random ID and no device ID; files older than 30 days are deleted.

## Runs for free

Nothing in BusKothay needs a paid service or an API key:

- Routes, maps and the starter bus stop list come from OpenStreetMap data (© OpenStreetMap contributors, ODbL); the app's map tiles come from [OpenFreeMap](https://openfreemap.org), free and with no API key.
- The server runs on a laptop. For a demo, put the phone on the same Wi-Fi, or expose the laptop with a free [Cloudflare quick tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/) (`cloudflared tunnel --url http://localhost:8000`).
- CI runs on GitHub Actions, free for public repositories.

## Roadmap

- [x] Backend core: validation, route matching, rider fusion, arrival estimates
- [x] WebSocket and HTTP API with live updates
- [x] Trace simulator, replay and synthetic evaluation
- [x] Rider app MVP (Android) with rule-based ride detection
- [x] Ride detection v2: classifier on how the phone moves (trained on synthetic trips for now)
- [ ] Retrain ride detection v2 on real labelled trips
- [x] Trip recorder in the app and labelled-trip evaluation tool
- [ ] Labelled trip collection on 3 pilot routes
- [x] Admin web: live dashboard and route editor with snap to roads
- [x] Website (PWA) for computers and phones, installable from the browser
- [ ] Redraw the 3 pilot routes along real roads (admin → Routes → Snap to roads)
- [x] Many bus companies: names, search, "near me", arrival time at your place, "which bus are you on?"
- [x] Bulk route import from CSV, snap to roads, routes from recorded rides
- [ ] Collect the stop lists of Dhaka's bus companies and import them
- [ ] "Which bus are you on?" in the Android app (the website has it)
- [ ] MVP demo (end of week 9)
- [ ] 2-week live pilot
- [ ] Evaluation report on real trips and demo video

## Contributing

Issues and pull requests are welcome. Please open an issue before starting a large change, and run `pytest`, `ruff check server simulator ml tools --config server/pyproject.toml` and `node --test server/tests/js/admin.test.cjs server/tests/js/ride.test.cjs` before you push.

## License

MIT. See [`LICENSE`](LICENSE).

---

Made in Dhaka by Allen Ahmed ([@MdBellalHosen](https://github.com/MdBellalHosen)).
