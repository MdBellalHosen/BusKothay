# BusKothay — Product Requirements Document

Last updated: 6 December 2026

## Overview

BusKothay shows where Dhaka's local buses are right now, using GPS from riders' phones instead of trackers fitted to buses. The MVP covers 3 routes on Android and ships as a one-semester final-year CSE project.

**Problem.** Dhaka's local buses run without public timetables and stop at many informal points. A commuter at a stop cannot tell whether the next bus is 2 minutes or 25 minutes away.

**Why existing tracking falls short.** Today's trackers depend on a GPS device or a driver app in each bus. That needs each private operator to agree, install and maintain it, so coverage stays limited to partner fleets.

**Core idea.** When a rider with the app boards a bus, the app detects the ride, matches the GPS trace to a known route and shares an anonymous position. Every other rider on that route sees live buses and an arrival estimate, with no hardware and no operator deal.

**Why it is a strong final-year project.** The app itself is simple; the value is in four hard problems underneath:

1. Ride detection: is this phone on a bus, a rickshaw, a CNG or walking?
2. Route matching: which route is this noisy GPS trace on?
3. Rider fusion: five riders on one bus must show as one bus, and fake reports must be dropped.
4. Arrival prediction: an ETA that holds up in Dhaka traffic.

## Market and competitor analysis

Live bus tracking in Dhaka exists, but every current system needs hardware, a driver app or an operator deal. BusKothay's only difference is that riders alone produce the data, which is both its edge and its biggest risk.

| Product | What it does | Where location comes from | Gap BusKothay targets |
| --- | --- | --- | --- |
| [Jatri](https://www.cbinsights.com/company/jatri) | Began in 2019 as bus tracking and e-ticketing in Bangladesh; now a B2B travel commerce platform | Partner bus operators | No longer focused on Dhaka local bus tracking |
| [Jaatra](https://play.google.com/store/apps/details?id=bd.jaatra.app) | Journey planner for MRT-6 and 100+ Dhaka bus routes; lists real-time vehicle tracking | Not stated on its listing | Data source and accuracy are not published |
| [Amader Lal Bus](https://digibanglatech.news/158565) (Dhaka University, Oct 2025) | Live position of DU buses and time to a student's stop | Driver app, Uber-style; some drivers lack smartphones | One fleet only, needs every driver to cooperate |
| [Route-finder apps](https://unb.com.bd/news/tag/125357) (6 listed by UNB) | Route lists, stops and fares | None: static data | No live position at all |
| [Amar Bus](https://dspace.bracu.ac.bd/xmlui/handle/10361/4206) (BRAC University thesis) | Nearest bus and arrival time at a stop | RFID tags and microcontrollers | Needs installed hardware |

**Positioning.** BusKothay needs no device, no driver and no operator. It can work on any route where riders carry the app, including buses whose operators run no tracking at all.

**What the project must prove.** Crowdsourced positions can be accurate enough to trust. The evaluation plan below measures exactly that.

## Goals, non-goals and success metrics

The MVP succeeds if riders on 3 pilot routes can see live buses and an arrival estimate they trust, measured against ground truth recorded on real trips.

**Goals**

- Live bus positions on 3 pilot routes, from rider phones only.
- Automatic ride detection: no "I'm on a bus" button needed.
- Arrival estimate at any stop on a pilot route.
- Privacy by design: no account needed to view, no raw trace stored with an identity.

**Non-goals for the MVP**

- Ticketing or payments.
- All Dhaka routes, intercity buses or the metro.
- An iOS app.
- An operator or driver dashboard.
- Turn-by-turn navigation.

**Success metrics** (targets set for this project, checked in the evaluation)

| Metric | Target | How it is measured |
| --- | --- | --- |
| Ride detection accuracy | 90% or more | Labelled trips: bus vs rickshaw, CNG, car, walking |
| Route matching accuracy | 90% or more | Matched route vs the route the tester actually rode |
| Bus position error | Median under 100 m | App position vs tester's own GPS log on the bus |
| Arrival estimate error | Median under 3 min, for arrivals within 20 min | Predicted vs actual arrival at test stops |
| Phone-to-map delay | Under 5 s | Server timestamps, sender to viewer |
| Battery cost while sharing | Under 5% per hour | Android battery stats on 2 test phones |

## Target users and user stories

Every rider is both a viewer and a data source: the app shares position only while it detects a bus ride, and shows live buses to everyone.

| Persona | Situation | Main need |
| --- | --- | --- |
| Daily commuter | Office worker riding the same route twice a day | Leave home at the right time instead of waiting at the stop |
| Student | Rides local buses to campus on a tight budget | Know which bus comes first and how crowded the wait will be |
| Contributing rider | Already on the bus with the app open or in the background | Help others without effort or a big battery cost |
| Project admin | The developer team during the pilot | Add routes and stops, watch data quality, remove bad reports |

| ID | As a | I want to | So that | Priority |
| --- | --- | --- | --- | --- |
| U1 | Commuter | See live buses on my route on a map | I know if one is close | P0 |
| U2 | Commuter | See an arrival estimate at my stop | I can plan when to walk out | P0 |
| U3 | Contributing rider | Share my position automatically once I board | I do not have to remember a button | P0 |
| U4 | Contributing rider | Pause sharing at any time | I stay in control of my location | P0 |
| U5 | Student | Search a destination and get the bus routes that go there | I can ride a route I do not know | P1 |
| U6 | Commuter | Get a notification when the bus is 5 minutes away | I do not watch the map the whole time | P1 |
| U7 | Admin | Draw a route and its stops on a map | New routes can be added without code | P1 |
| U8 | Admin | See and drop suspicious reports | Fake positions do not reach riders | P1 |
| U9 | Commuter | Report a rough crowd level on the bus | Others can pick a less crowded bus | P2 |

## Functional requirements and MVP scope

The MVP is every P0 item: a working loop from a rider's phone to another rider's map, plus a trace simulator so the system can be demonstrated without a crowd. P1 is the target for the final submission; P2 only if time allows.

| ID | Requirement | Part | Priority |
| --- | --- | --- | --- |
| FR1 | Map of a chosen route with its stops and live buses | Rider app | P0 |
| FR2 | Arrival estimate at a chosen stop, refreshed every 10 to 15 s | Rider app | P0 |
| FR3 | Detect a bus ride in the background from speed, stop pattern and Android activity recognition | Rider app | P0 |
| FR4 | During a detected ride, send position every 5 s; stop by itself when the ride ends | Rider app | P0 |
| FR5 | Sharing on/off switch and a visible notification while sharing | Rider app | P0 |
| FR6 | Bangla and English interface | Rider app | P0 |
| FR7 | Accept position pings over WebSocket, validate them and rate-limit each device | Backend | P0 |
| FR8 | Match each ping to a route and direction (map matching) | Backend | P0 |
| FR9 | Merge pings from riders on the same bus into one virtual bus | Backend | P0 |
| FR10 | Arrival estimate service: distance over recent speed as the baseline | Backend | P0 |
| FR11 | Push live bus updates to viewers subscribed to a route | Backend | P0 |
| FR12 | Trace simulator: replay recorded trips as virtual riders | Backend | P0 |
| FR13 | Search a destination or stop and list routes that serve it | Rider app | P1 |
| FR14 | "Bus is 5 minutes away" notification | Rider app | P1 |
| FR15 | Offline cache of routes and stops | Rider app | P1 |
| FR16 | Drop fake or broken reports: impossible speed, far off-route, low-trust device | Backend | P1 |
| FR17 | Machine-learned arrival model trained on stored trips | Backend | P1 |
| FR18 | Route and stop editor on a map | Admin web | P1 |
| FR19 | Live data-quality dashboard: active riders, buses, dropped reports | Admin web | P1 |
| FR20 | Rider crowd-level report | Rider app | P2 |

## Technical approach

Phones decide on their own when they are on a bus and only then send GPS pings; the server matches pings to routes, merges them into buses, predicts arrivals and pushes updates to viewers.

```mermaid
flowchart LR
    R["Rider phone<br/>detects a bus ride on the device<br/>pings every 5 s"] --> I
    subgraph S["BusKothay server (FastAPI)"]
        I["1. Ingest and validate"] --> M["2. Route matching"]
        M --> F["3. Rider fusion"]
        F --> E["4. Arrival estimate"]
    end
    P[("Routes (GeoJSON)<br/>learned segment<br/>travel times")] --> E
    E --> D[("Live buses per route<br/>memory, optional Redis")]
    D -- "live updates (WebSocket)" --> V["Viewer phone"]
    A["Admin web<br/>route and stop editor<br/>data-quality dashboard"] --> P
```

Riders' phones are the only data source. Every ping passes the four server steps in order, and viewers receive merged buses, never raw pings.

### 1. Ride detection (on the phone)

- **Inputs:** GPS speed, Android activity recognition ("in vehicle"), stop-and-go pattern, accelerometer variance, and distance to the nearest known route.
- **Version 1, rules:** in a vehicle, and the trace stays within 30 m of a known route for 2 minutes, with stops near known bus stops.
- **Version 2, model:** a small classifier (random forest, then a TFLite model) trained on labelled trips: bus, rickshaw, CNG, car, walking.
- **Features:** mean and variance of speed, stops per km, stop length, whether stops line up with bus stops, acceleration statistics.
- Runs on the phone, so raw sensor data never leaves the device.

### 2. Route matching (server)

- Each route is stored once as a line with its ordered stops (GeoJSON), and used in both directions.
- Because bus routes are known lines, matching is route-constrained hidden Markov map matching (after Newson and Krumm, 2009): each phone keeps one hypothesis per route and direction, so no external routing engine such as OSRM is needed.
- *Where:* each fix is scored by its distance from each route's line, with a capped cost so one GPS outlier cannot decide.
- *Which way:* positions along the route are fitted as never decreasing and as never increasing (isotonic regression); the better fit gives the direction. A bus stuck in a jam gives no direction evidence instead of noise.
- Many routes share the same main roads. The system keeps a probability per candidate route, shows "route A or B" meanwhile, and confirms one only after it leads with 0.95 probability for 3 fixes in a row and the phone has moved at least 100 m along it.

### 3. Rider fusion (server)

- Two riders are on the same bus if they share route and direction, stay within about 50 m along the route, and move at similar speed for 60 s.
- Clustering on "distance along route + time" groups the pings; each cluster becomes one virtual bus.
- The bus position is the median of its riders' positions, so one bad phone does not move the bus.
- Reports are dropped for impossible speed, sudden jumps, far off-route positions, or Android's mock-location flag. New devices start with low weight and gain trust over consistent trips.

### 4. Arrival estimate (server)

- **Baseline:** remaining distance along the route divided by the bus's recent speed.
- **Improved:** travel time per road segment by hour of day, learned from stored trips and blended with live speed; a gradient-boosted model (LightGBM) if data allows.
- The evaluation reports both, so the gain of the model over the baseline is visible.

### Tech stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Rider app | Kotlin, Jetpack Compose, MapLibre with OpenStreetMap tiles, Fused Location Provider, Activity Recognition API, TensorFlow Lite | Native Android gives the best background location and battery control |
| API and real time | Python FastAPI with WebSockets | One language for API, matching and ML |
| Live state and fan-out | In memory; optional Redis pub/sub channel per route | One process is enough for the pilot; Redis lets several API processes serve viewers |
| Routes and trips | GeoJSON route files; JSON Lines trip files with 30-day retention (PostgreSQL + PostGIS when the admin editor needs it) | Zero setup for the MVP |
| Map matching | Built-in route-constrained matcher (pure Python) | Only known bus routes matter, so no routing engine is needed; free and light |
| Machine learning | scikit-learn, LightGBM, TensorFlow Lite | Small models that run on a laptop and a phone |
| Admin web | React with MapLibre | Route editor and data-quality dashboard |
| Deployment | Docker Compose on one VPS | Simple to run and to demo |

## Non-functional requirements

Privacy and battery decide whether riders keep sharing, so both are hard requirements, not polish.

| Area | Requirement |
| --- | --- |
| Privacy | Viewing needs no account. Contributors get a random device ID that rotates every day; no name or phone number is stored with pings. |
| Privacy | Only rides are shared: the first and last 200 m of each ride are trimmed so homes and offices are never revealed. |
| Privacy | Raw pings are deleted after 30 days; only per-segment travel times are kept for the arrival model. |
| Consent | A clear first-run screen explains what is shared and when; one tap pauses sharing. |
| Battery | Adaptive GPS rate: slow while idle, every 5 s only during a ride; target under 5% per hour while sharing. |
| Mobile data | Pings are about 100 bytes; at one every 5 s that is roughly 70 KB per hour of riding. |
| Latency | Under 5 s from a rider's phone to a viewer's map. |
| Freshness | Every bus shows "last updated N s ago"; a bus with no ping for 90 s fades, then disappears. |
| Scale (MVP) | One VPS handles 500 sharing riders and 5,000 viewers, proven with the trace simulator under load. |
| Security | TLS everywhere, per-device rate limits, server-side validation of every ping, signed app tokens. |
| Language | Bangla first, English second, readable at large text sizes. |

## Cold-start strategy and pilot plan

The system is built and tested on recorded trips first, so it works in a demo even with zero live users; a small live pilot then proves it on real roads.

1. **Choose 3 pilot routes** that the team and friends ride every day. At least two should share a main road, to test route ambiguity.
2. **Map the routes and stops** in the admin editor, checked against an actual ride on each.
3. **Collect labelled trips** with a debug build that records GPS and sensors plus a manual label: bus, rickshaw, CNG, car or walking. Target: about 50 bus trips per route and 50 non-bus trips.
4. **Replay trips in the simulator** with time offsets, so one route carries many buses at once. Inject noise and fake reports to test the filters.
5. **Run a 2-week live pilot** with 20 to 30 classmates and friends on the pilot routes, and measure every success metric.
6. **After the project:** grow through university groups and Facebook commuter groups, and show each contributor how many riders their trip helped.

## Evaluation plan

Each of the four hard problems is measured against ground truth and against a simple baseline, so the report shows how much the method adds.

**Ground truth.** On every test trip one tester carries a logging phone, labels the mode, and taps a button when the bus reaches each stop. Labelled trips are split 70/30 into training and test sets by day, never by ping, so test days are unseen.

| Component | Metric | Baseline it must beat |
| --- | --- | --- |
| Ride detection | Accuracy, precision and recall per mode; confusion matrix | Android activity recognition "in vehicle" alone |
| Route matching | Share of trips matched to the right route and direction; time to confirm | Nearest route line to the raw GPS point |
| Rider fusion | Share of buses shown once (no duplicates, no merges); position error in m | One bus per rider, no merging |
| Fake-report filter | Share of injected fake reports dropped; share of real reports wrongly dropped | No filter |
| Arrival estimate | Median and 90th-percentile error in minutes, by time of day | Distance over recent speed |
| System | Phone-to-map delay at 50, 500 and 1,000 simulated riders | Target in the requirements |
| Battery | % per hour while sharing, on 2 phone models | Target in the requirements |

## Timeline

The plan assumes a 14-week semester. Scope freezes at the end of week 4 and the full loop works by week 9, so a slipped model still leaves time for the pilot and report.

| Work | Weeks |
| --- | --- |
| Proposal and route choice | W1–W2 |
| Labelled trip collection | W2–W5 |
| Backend core | W3–W6 |
| Rider app MVP | W4–W8 |
| **Milestone: scope freeze** | **end of W4** |
| Route matching and fusion | W6–W9 |
| Simulator and load test | W7–W9 |
| **Milestone: MVP demo** | **end of W9** |
| Arrival estimate model | W9–W11 |
| Live pilot | W11–W12 |
| Evaluation, report, demo | W12–W14 |
| **Milestone: final submission** | **end of W14** |

## Risks and open questions

The two risks most likely to sink the project are too few live riders and too much scope for one semester; both are handled by design, not by hope.

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Too few riders for live data (cold start) | High | High | Trace simulator, a fixed pilot group, only 3 routes |
| Scope grows beyond one semester | High | High | P0 first; scope frozen at the end of week 4 |
| Several routes share the same main road | High | Medium | Probability per route; show "route A or B" until the routes split |
| A car or CNG is mistaken for a bus | Medium | High | Stops must line up with bus stops; several riders must agree |
| Android kills background work or limits location (battery savers, foreground-service rules, Play Store background-location review) | Medium | Medium | Foreground service with a notification during rides; pilot through internal testing or a direct APK; test on Xiaomi and Samsung phones |
| GPS noise under flyovers and between tall buildings | Medium | Medium | Map matching and median fusion |
| Riders refuse to share location | Medium | High | Trimmed ride ends, rotating IDs, 30-day deletion, one-tap pause |
| Fake or spam reports | Low in the pilot | Medium | Speed and jump checks, mock-location flag, device trust |

**Open questions**

- [ ] Which 3 routes will the pilot use?
- [ ] Solo project or a team? The scope above assumes 1 to 3 people.
- [ ] Does the supervisor expect a research paper or only a report and demo?
- [ ] What is the submission date? The timeline assumes a 14-week semester.
- [ ] Which free map tile provider fits the pilot's traffic?

## Sources

- [Jatri company profile, CB Insights](https://www.cbinsights.com/company/jatri)
- [Jaatra: Dhaka Bus & Transit, Google Play listing](https://play.google.com/store/apps/details?id=bd.jaatra.app)
- [DU Dives into Digital Drive with 'Amader Lal Bus' App, DigiBangla Tech News, 21 Oct 2025](https://digibanglatech.news/158565)
- [Dhaka Bus Route Apps, UNB](https://unb.com.bd/news/tag/125357)
- [Public transport tracking through mobile application using RFID (Amar Bus), BRAC University thesis](https://dspace.bracu.ac.bd/xmlui/handle/10361/4206)
- Newson, P. and Krumm, J. (2009), "Hidden Markov Map Matching Through Noise and Sparseness", ACM SIGSPATIAL GIS.
