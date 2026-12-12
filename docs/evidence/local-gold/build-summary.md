# Local Gold build summary

**Local build on synthetic data, not a cloud run.** The demand pattern is an assumption written for this project.

- Settings: seed 42, 14 days, about 6000 requests a day, 400 drivers, 1000 riders
- Active zones need at least 200 requests in total
- Trips dropped because their 'requested' event was stored as late: 2347
- Trips flagged with an event time earlier than the previous step (injected late events): 1712
- Payments whose trip is not in fact_trips (the trip's 'requested' event was dropped): 2015

## What Bronze and Silver did

| Stream | Generated | After chaos | Injected duplicates | Injected late | Injected bad | Quarantined | Silver | Late stored | Duplicates removed |
|---|---|---|---|---|---|---|---|---|---|
| trips | 333875 | 340434 | 6559 | 10019 | 3398 | 3398 | 325012 | 5465 | 6559 |
| gps | 308997 | 315068 | 6071 | 9359 | 3151 | 3151 | 300657 | 5189 | 6071 |
| payments | 76976 | 78494 | 1518 | 2172 | 772 | 772 | 75076 | 1128 | 1518 |

## Tables written

| Table | Rows |
|---|---|
| dim_zone | 420 |
| dim_date | 14 |
| fact_trips | 85024 |
| fact_payments | 75076 |
| mart_daily_revenue | 14 |
| mart_payment_methods | 60 |
| mart_zone_demand_15min | 161280 |

No phone numbers or emails are written to any table.
