# BusKothay evaluation (synthetic data)

These numbers come from **simulated** buses and riders on the three sample routes, not from real phones.
They show that the pipeline works end to end and give a baseline to beat; the real evaluation uses
recorded trips from the pilot (see docs/PRD.md, Evaluation plan).

Training scenario seed 1 (84 stored trips trained the arrival model); test scenario seed 2: 108 riders, 20095 real pings, 2069 pings from fake devices.

| Metric | Result | PRD target |
| --- | --- | --- |
| Route matching: confirmed pings on the right route and direction | 100.0% | >= 90% |
| Baseline: nearest route line to the raw point | 31.2% | - |
| Not yet confirmed: true route among the candidates shown | 99.6% | - |
| Riders confirmed on the wrong route first | 0 of 108 | - |
| Riders never confirmed (rode only a road shared by several routes) | 18 of 108 | - |
| Time to confirm the route (median / 90th pct) | 54 s / 683 s | - |
| Active buses shown with a confirmed route | 77.0% | - |
| Active buses shown at all (confirmed, or as "route A or B") | 98.2% | - |
| Duplicate buses (one real bus shown twice) | 1.4% of shown | - |
| Mixed buses (riders of two real buses merged) | 2.4% of shown | - |
| Bus position error (median / 90th pct) | 8 m / 23 m | median < 100 m |
| Arrival error, segment model (median / 90th pct) | 1.2 min / 3.8 min | median < 3 min |
| Arrival error, baseline distance/speed (median / 90th pct) | 1.8 min / 7.4 min | - |
| Fake devices that ever appeared on the map | 0 of 6 | 0 |
| Real pings dropped (simulated GPS outliers) | 25 of 20095 (0.12%) | - |
| Server CPU per ping | 0.26 ms | - |

Real pings dropped by reason: jump: 25.

Regenerate with `python -m simulator.evaluate --out docs/evaluation.md`.
