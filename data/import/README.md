# Adding every Dhaka bus

**What is here now:** `buses.csv` lists 182 Dhaka local bus routes (about
150 companies) with their stops in order, Bangla names, and service type and
hours where known. The route lists were compiled from the local bus pages
of [Dhaka TC](https://www.dhakatc.com/info/localbus/all); check reuse terms
with them before publishing the data elsewhere. Stop positions come from
OpenStreetMap (below) and, for about 100 stops not mapped as bus stops
there, from OpenStreetMap's place search (Nominatim). A few stops are marked
`approx` in `stops.csv`; check them in the admin editor. Stops whose place
could not be found were left out of their routes (Signal, Sura Bari, Jarun,
Kashimpur, Chalantika Moor, Shimultola, Savar Cantonment).

BusKothay can track any number of bus companies. What it needs for each one
is **its name and its stops in order**. There is no free, open, complete list
of Dhaka's routes (DTCA counts about 388, legal and illegal), so the list has
to be collected: from the route board on the bus, from riders, or from your
own trips. This folder makes that quick.

## 1. The stop list: `stops.csv`

About **400 Dhaka bus stops with coordinates** are included. They come
from the bus stops mapped in [OpenStreetMap](https://www.openstreetmap.org)
(© OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/)),
cleaned up: duplicates on both sides of a road are merged, and bus company
counters are left out. The `source` column says `osm` for these; a few stops
OpenStreetMap did not have are marked `approx` (approximate position; check
them in the admin editor).

Because the stops come from OpenStreetMap, this file is under the ODbL:
keep the credit line above if you share it, and share improvements to it
under the same license.

```csv
id,name,name_bn,lat,lon,aliases,source
rampura-bridge,Rampura Bridge,রামপুরা ব্রিজ,23.76792,90.42317,Rampura,osm
```

- `id`: lowercase letters, digits and `-` (used in links and files)
- `aliases`: other names people use, separated by `;`
- Two different places with the same name get different ids, for example
  `college-gate` (Mohammadpur) and `college-gate-tongi`. In `buses.csv`,
  use the id for those.
- A stop that is missing: find it on [openstreetmap.org](https://www.openstreetmap.org),
  right-click → *Show address*, and copy the two numbers (lat first).

## 2. The bus list: `buses.csv`

One row per bus company route. `via` is the stops in riding order, separated
by `>`. A stop can be written as its id, its English name, its Bangla name or
an alias, and spelling differences are forgiven (Motijeel = Motijheel).

```csv
route_id,company,company_bn,other_names,via
ramjan,Ramjan Paribahan,রমজান পরিবহন,Romjan;Ramzan,Abdullahpur > Airport > Kuril > Badda > Rampura > Malibagh
```

- `route_id` may be empty: it is made from the company name.
- `other_names`: other spellings people will search for, separated by `;`.
- A company with two different routes gets two rows with two `route_id`s
  (for example `ramjan-1` and `ramjan-2`).
- See `buses.example.csv` for two complete (made-up) examples.

## 3. Import

From the repository folder:

```bash
python -m tools.import_routes --buses data/import/buses.csv --dry-run   # check only
python -m tools.import_routes --buses data/import/buses.csv             # write data/routes/route-<id>.geojson
```

Problems (an unknown stop name, a repeated id) are listed and those rows are
skipped; the others are written. Fix the list and run it again (`--force`
replaces routes that already exist).

## 4. Snap to real roads

The imported lines go straight from stop to stop. This makes them follow the
roads, using the free OSRM demo server, and moves each stop onto its road:

```bash
python -m tools.snap_routes
```

It needs internet and waits about a second between routes (the demo
server's rule), so 300 routes take a few minutes. Car routing is a good guess
for buses but not always right: open each new route once in the admin web
(`/admin` → *Routes*) and fix anything odd. Then restart the server.

## Another way: riders map routes

In the Android app's **Record trips** screen, a rider picks *Bus*, types the
company name (for example *Ramjan Paribahan*), records the ride and taps
*Bus at stop* at every stop. After the upload, the admin web's *Live* tab
lists the trip with a **Make route** button: it opens a new route drawn from
the ride, with a stop at every tap. Name the stops, save, done.
