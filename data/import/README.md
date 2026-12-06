# Adding every Dhaka bus

BusKothay can track any number of bus companies. What it needs for each one
is **its name and its stops in order**. There is no free, open, complete list
of Dhaka's routes (DTCA counts about 388, legal and illegal), so the list has
to be collected: from the route board on the bus, from riders, or from your
own trips. This folder makes that quick.

## 1. The stop list: `stops.csv`

A starter list of about 50 well-known stops is included. **The coordinates
are approximate**; step 4 moves every stop onto the nearest road, and you can
drag any stop in the admin editor.

```csv
id,name,name_bn,lat,lon,aliases
rampura-bridge,Rampura Bridge,রামপুরা ব্রিজ,23.7685,90.4230,Rampura
```

- `id`: lowercase letters, digits and `-` (used in links and files)
- `aliases`: other names people use, separated by `;`
- To find a stop's coordinates: open it on [openstreetmap.org](https://www.openstreetmap.org), right-click → *Show address*, copy the two numbers (lat first).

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
