# BusKothay 🚌

**Live Dhaka local bus tracking, crowdsourced from riders' phones. No bus hardware, no driver app, no operator deal.**

### 🌐 Live website: **[https://buskothay-756b.onrender.com](https://buskothay-756b.onrender.com/)**

[![Open the website](https://img.shields.io/badge/Open-Website-2e7d32?style=for-the-badge)](https://buskothay-756b.onrender.com/) [![Admin dashboard](https://img.shields.io/badge/Admin-Dashboard-1565c0?style=for-the-badge)](https://buskothay-756b.onrender.com/admin) [![Status](https://img.shields.io/badge/Status-Page-6a1b9a?style=for-the-badge)](https://buskothay-756b.onrender.com/status) [![API docs](https://img.shields.io/badge/API-Docs-ef6c00?style=for-the-badge)](https://buskothay-756b.onrender.com/docs)

> Status: final-year CSE project, working end to end: server, website, Android app and admin web, with **182 Dhaka local bus routes**. Next: a live pilot with real riders.

When a rider boards a bus, the app or website shares an anonymous position (after the rider picks their bus, or once the phone detects the ride). The server matches it to the bus's route, merges riders on the same bus, and everyone else sees where the bus is and how many minutes until it reaches them.

## Live demo

| | Link |
| --- | --- |
| 🌐 Website (rider app) | **[buskothay-756b.onrender.com](https://buskothay-756b.onrender.com/)** |
| 🛠️ Admin dashboard | **[buskothay-756b.onrender.com/admin](https://buskothay-756b.onrender.com/admin)** (live map, data quality, route editor; editing needs the admin token) |
| 📊 Status page | [buskothay-756b.onrender.com/status](https://buskothay-756b.onrender.com/status) |
| 📖 API docs | [buskothay-756b.onrender.com/docs](https://buskothay-756b.onrender.com/docs) |

The demo runs in **demo mode**: the buses on the map are simulated (a bus about every 10 minutes each way on 12 busy routes such as Ramjan, Bikash, Raida, Victor and Turag), and the website says so in a yellow banner. Real phones can share too and show up alongside, on any of the 182 routes. Try it: search *Ramjan*, open it, and press **Where is it? When will it reach me?** The demo is hosted for free on Render ([how](#live-demo-hosting)). A free Render service sleeps after 15 minutes without visitors, so the first visit after a quiet spell takes about a minute.

---

## Table of contents

- [Live demo](#live-demo)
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
- [Data sources](#data-sources)
- [Runs for free](#runs-for-free)
- [Live demo hosting](#live-demo-hosting)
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
- Synthetic buses, riders and fake devices, on the sample routes or all 182 Dhaka routes
- Replays synthetic or recorded trips into a running server for demos; the server's **demo mode** (`BUSKOTHAY_DEMO=1`) runs it built in
- Offline evaluation against ground truth ([results](docs/evaluation.md))

**Website (working, at `/`)**
- The rider app in any browser: every live bus in the city on the map, find your bus by name, see where it is and when it reaches you, buses near you, arrival times at a stop, ride sharing while the page is open
- Installable on a phone (Add to Home screen) and opens like an app; Bangla and English
- **🔔 Tell me at 5 min**: a sound, vibration and notification when the bus is 5 minutes away (while the page is open)
- Works on a bad connection: the app and the routes you have opened still load offline

**Rider app (Android, working)**
- Live buses on a map (free OpenStreetMap tiles), bus search by name, stop picker, arrival times at your stop
- **I'm on this bus**: tells the server which company's bus the phone is on, and starts sharing at once
- **🔔 Tell me when the bus is 5 min away**: pick your stop, tap the button, close the app; a notification rings when the bus is close (checks every 20 s, gives up after an hour)
- Offline: the bus list and the routes and stops you have opened are saved on the phone and open without internet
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

Open http://localhost:8000 for the website (the rider app), http://localhost:8000/admin for the admin dashboard, http://localhost:8000/status for a live status page and http://localhost:8000/docs for the interactive API. `--host 0.0.0.0` lets a phone on the same Wi-Fi reach the server.

From the repository root (no `cd server`), use `uvicorn buskothay.api.main:app --app-dir server --host 0.0.0.0`.

**Buses on the map without riding:** start the server with `BUSKOTHAY_DEMO=1` (Windows Git Bash: `BUSKOTHAY_DEMO=1 uvicorn ...`; PowerShell: `$env:BUSKOTHAY_DEMO=1` first), or keep the server as is and run `python -m simulator.replay --url http://localhost:8000` in a second terminal.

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

1. **Get the APK.** Easiest: open the repository's [**Releases**](https://github.com/MdBellalHosen/BusKothay/releases) page and download **BusKothay.apk** from *Latest APK* (or a version like v1.0.0) straight on the phone. A maintainer makes a new one with **Actions → Release APK → Run workflow**, or by pushing a tag such as `v1.0.0`. Also: every pull request and every push to `main` builds one for free on GitHub Actions: open the repository's **Actions** tab, pick the latest **CI** run, and download **buskothay-debug-apk** under *Artifacts* (you must be signed in to GitHub). Unzip it and install `app-debug.apk` on the phone (allow installing unknown apps). Or open the `android` folder in Android Studio and press Run.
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

Many companies drive the same roads (Mirpur Road, Pragati Sarani), and GPS alone cannot tell which company's bus a phone is on until the routes split. So the website (**Which bus are you on?**) and the Android app (**I'm on this bus**) ask sharers. That answer is a strong hint to route matching, and sharing starts at once while the rider is on that bus's road; the GPS can still overrule a wrong answer within a few fixes. In a simulated full city, 93% of buses show on the map when 80% of riders pick their bus, against 46% when nobody does.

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
| GET | `/health` | Liveness check; `"demo": true` when the buses are simulated |
| GET | `/routes` | List routes, with bus company names |
| GET | `/search?q=ramjan` | Find buses by company, route or stop name; forgiving spelling, Bangla works |
| GET | `/near?lat=..&lon=..&radius_m=500` | Buses that pass near a place, with arrival times there |
| GET | `/routes/{route_id}/eta-to?lat=..&lon=..` | Where a route's buses are and when each reaches a place |
| GET | `/buses` | Every live bus in the city (the website's home map, admin) |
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

## Data sources

- **Bus routes:** the company names and ordered stop lists in `data/import/buses.csv` were compiled from the local bus pages of [Dhaka TC](https://www.dhakatc.com/info/localbus/all). Their terms restrict republishing without their written consent: ask them (info@town-center.net) before reusing the list elsewhere.
- **Stop positions:** bus stops mapped in [OpenStreetMap](https://www.openstreetmap.org) and OpenStreetMap place search (Nominatim), © OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/). A few are approximate and marked `approx` in `data/import/stops.csv`.
- **Road shapes:** the free [OSRM](https://project-osrm.org) demo server, from OpenStreetMap data.

## Runs for free

Nothing in BusKothay needs a paid service or an API key:

- Routes, maps and the starter bus stop list come from OpenStreetMap data (© OpenStreetMap contributors, ODbL); the app's map tiles come from [OpenFreeMap](https://openfreemap.org), free and with no API key.
- The server runs on a laptop. For a demo, put the phone on the same Wi-Fi, or expose the laptop with a free [Cloudflare quick tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/) (`cloudflared tunnel --url http://localhost:8000`).
- CI runs on GitHub Actions, free for public repositories.
- The public demo runs on a free Render web service.

## Live demo hosting

The [live demo](#live-demo) is a free [Render](https://render.com) web service (no credit card; 512 MB, 0.1 CPU). `render.yaml` describes it: the Docker image from `deploy/render/Dockerfile`, demo mode on 12 busy routes, and a random admin token.

One-time setup:

1. Sign in at [dashboard.render.com](https://dashboard.render.com) with **GitHub**.
2. **New → Blueprint** → connect the `MdBellalHosen/BusKothay` repository → **Apply**. Render reads `render.yaml` and creates the `buskothay` web service.
   (The demo was set up from the public repository URL instead: **New → Blueprint → Public Git Repository** → `https://github.com/MdBellalHosen/BusKothay`. That needs no GitHub connection, but then Render does not redeploy by itself: after a merge, open the service and press **Manual Deploy → Deploy latest commit**. Connecting the GitHub account that owns the repository turns on automatic deploys.)
3. After the first build (about 5 minutes) the service shows *Live* at its URL, here https://buskothay-756b.onrender.com.
4. Admin token: open the service → **Environment** → `ADMIN_TOKEN` → reveal. Paste it into the box at the top of `/admin` to save route edits.

The free service sleeps after 15 minutes without visitors and wakes on the next visit (about a minute). Its disk is not kept between restarts, so route edits made in the demo's admin web are lost on the next deploy: edit routes in the repository instead. To simulate other routes, change `DEMO_ROUTES` under **Environment** (all 182 routes need more CPU than the free instance has).

## Roadmap

Done:

- [x] Backend core: validation, route matching, rider fusion, arrival estimates
- [x] WebSocket and HTTP API with live updates
- [x] Trace simulator, replay and synthetic evaluation
- [x] Rider app MVP (Android) with rule-based ride detection
- [x] Ride detection v2: classifier on how the phone moves (trained on synthetic trips for now)
- [x] Trip recorder in the app and labelled-trip evaluation tool
- [x] Admin web: live dashboard and route editor with snap to roads
- [x] Website (PWA) for computers and phones, installable from the browser
- [x] Many bus companies: names, search, "near me", arrival time at your place, "which bus are you on?"
- [x] Bulk route import from CSV, snap to roads, routes from recorded rides
- [x] 182 Dhaka bus routes imported, with route lines snapped to real roads
- [x] "I'm on this bus" in the Android app
- [x] Public live demo (free Render web service, demo mode)
- [x] Every live bus in the city on the website's home map
- [x] Arrival times that start right for new buses (no slow start after a restart)
- [x] "Bus is 5 minutes away" alert (Android app and website)
- [x] Offline routes and stops (Android app and website)
- [x] APK on the GitHub Releases page

Still to do (needs real riders, not code):

- [ ] Labelled trip collection on 3 pilot routes (about 50 bus trips per route, plus rickshaw, CNG and walking trips)
- [ ] Retrain ride detection v2 on those real trips
- [ ] 2-week live pilot with 20 to 30 riders
- [ ] Evaluation report on real trips and demo video

Later:

- [ ] The rest of Dhaka's roughly 388 routes
- [ ] Crowd level on the bus, reported by riders
- [ ] Keep the learned arrival model across server restarts on the free host

## Contributing

Issues and pull requests are welcome. Please open an issue before starting a large change, and run `pytest`, `ruff check server simulator ml tools --config server/pyproject.toml` and `node --test server/tests/js/admin.test.cjs server/tests/js/ride.test.cjs` before you push.

## License

MIT. See [`LICENSE`](LICENSE).

---

Made in Dhaka by Allen Ahmed ([@MdBellalHosen](https://github.com/MdBellalHosen)).
