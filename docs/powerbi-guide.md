# Power BI guide: the UrbanPulse dashboards

**Synthetic data, local files.** Every page says "Synthetic data" in its title. The report reads CSV files made by `python -m ml.local_gold` and `python -m ml.train_surge_model`. The `.pbix` file is kept outside the repository, because it contains data and the pre-commit hook blocks files over 1 MB. The screenshots are in `docs/evidence/powerbi/` (`model.png`, `ops.png`, `finance.png`, `executive.png`).

## 1. Create the data

```
python -m ml.local_gold
python -m ml.train_surge_model
```

This writes CSV files to `data\local_gold\` and `data\ml\predictions.csv`. No phone numbers or emails are written to any of them.

## 2. Load the files

In Power BI Desktop choose **Get data, Text/CSV** and load each file with **Load** (not Transform):

| File | Power BI table |
|---|---|
| `data\local_gold\dim_zone.csv` | dim_zone |
| `data\local_gold\dim_date.csv` | dim_date |
| `data\local_gold\fact_trips.csv` | fact_trips |
| `data\local_gold\fact_payments.csv` | fact_payments |
| `data\local_gold\mart_daily_revenue.csv` | mart_daily_revenue |
| `data\local_gold\mart_payment_methods.csv` | mart_payment_methods |
| `data\local_gold\mart_zone_demand_15min.csv` | mart_zone_demand_15min |
| `data\ml\predictions.csv` | predictions |

Check the data types in the Table view: timestamps (`requested_at`, `paid_at`, `window_start`, `target_window`) as Date/Time, `date` as Date, fares and amounts as Decimal number. In `dim_zone`, set `zone_lat` to the Latitude category and `zone_lng` to Longitude, and set both to **Don't summarize**.

## 3. Extra columns

Added in the Table view with **New column** (set the type to Date where it says so):

```
request_date = DATE(YEAR(fact_trips[requested_at]), MONTH(fact_trips[requested_at]), DAY(fact_trips[requested_at]))
paid_date = DATE(YEAR(fact_payments[paid_at]), MONTH(fact_payments[paid_at]), DAY(fact_payments[paid_at]))
Target Date = DATE(YEAR(predictions[target_window]), MONTH(predictions[target_window]), DAY(predictions[target_window]))
Target Hour = HOUR(predictions[target_window])
Day Type = IF(dim_date[is_weekend] = 1, "Weekend", "Weekday")
```

`Target Date` and `Target Hour` belong to `predictions`, and `Day Type` belongs to `dim_date`.

## 4. Relationships

Four relationships, all many to one, single direction and active:

| From (many) | To (one) |
|---|---|
| `fact_trips[pickup_zone_id]` | `dim_zone[zone_id]` |
| `predictions[zone_id]` | `dim_zone[zone_id]` |
| `fact_trips[request_date]` | `dim_date[date]` |
| `fact_payments[paid_date]` | `dim_date[date]` |

Power BI may guess an extra relationship between `fact_payments` and `fact_trips`. Delete it, because it creates two routes to `dim_date` (an "ambiguous path" error). The three `mart_` tables stay unconnected on purpose.

A check table of `dim_date[day_name]` with the count of `payment_id` should total 75,076. A blank row of 79 payments is expected: they are dated just outside the 14-day calendar.

## 5. Measures

In `fact_trips`:

```
Trips = COUNTROWS(fact_trips)
Completed Trips = CALCULATE(COUNTROWS(fact_trips), fact_trips[status] = "completed")
Cancelled Trips = CALCULATE(COUNTROWS(fact_trips), fact_trips[status] = "cancelled")
Cancellation Rate = DIVIDE([Cancelled Trips], [Completed Trips] + [Cancelled Trips])
Revenue = CALCULATE(SUM(fact_trips[fare]), fact_trips[status] = "completed")
Avg Fare = DIVIDE([Revenue], [Completed Trips])
Avg Wait (min) = DIVIDE(AVERAGE(fact_trips[wait_seconds]), 60)
Avg Wait (sec) = AVERAGE(fact_trips[wait_seconds])
```

In `fact_payments`:

```
Payments = COUNTROWS(fact_payments)
Payment Success Rate = DIVIDE(CALCULATE(COUNTROWS(fact_payments), fact_payments[status] = "SUCCESS"), [Payments])
```

In `predictions`:

```
Predicted Demand = SUM(predictions[predicted_requests])
Actual Demand = SUM(predictions[actual_requests])
Forecast MAE = AVERAGEX(predictions, ABS(predictions[predicted_requests] - predictions[actual_requests]))
High Surge Zones = CALCULATE(DISTINCTCOUNT(predictions[zone_id]), predictions[predicted_band] = "high")
```

`Cancellation Rate` and `Payment Success Rate` are formatted as percentages.

**What "wait" means:** `wait_seconds` is the time from the ride request to a driver accepting it, not the wait for pickup. It is blank for trips that were never accepted and for trips whose event times conflict because of injected late events.

## 6. The three pages

A page navigator (top left) links the pages.

**Ops (forecast view)**
- Dropdown slicers: `zone_id`, `Target Date`, `Target Hour`
- Scatter chart: X = `zone_lng`, Y = `zone_lat`, size = Predicted Demand, legend = `predicted_band` (high dark red, moderate orange, none blue). The Map visual was being retired, so a scatter chart is used instead.
- Line chart: Actual Demand and Predicted Demand by `target_window`. **Edit interactions** is used so the hour slicer does not filter this chart.
- Cards: Forecast MAE and High Surge Zones for the selected hour
- Table: the top 10 zones by Predicted Demand (Top N filter), with idle supply and the surge multiplier
- A **Reset view** button (a bookmark called "Reset Ops") restores all zones, 14 Nov 2026 and hour 18. In that saved view the report shows 3 high-surge zones and a Forecast MAE of 0.74.
- The zone `Z_18.43_73.75` has no predictions, so it shows blank. That is expected.

**Finance**
- Cards: Revenue, Completed Trips, Avg Fare and Payment Success Rate. Fares are in rupees, because the simulator's fare model is in INR.
- Column chart: revenue by date (`mart_daily_revenue`)
- Line chart: Cancellation Rate by date, on an axis of 0 to 20%
- Stacked bar: payments by method, split by status

**Executive**
- A combined card with Trips, Revenue, Cancellation Rate and Avg Wait
- Stacked column chart: Trips by date, coloured by Day Type
- Card: Forecast MAE over all test predictions
- A text box with the baseline errors from `docs/evidence/ml/model-results.md`

## 7. Reading the numbers

- All values come from synthetic data, so they show that the pipeline and the report work. They say nothing about real Pune demand.
- Totals to cross-check: 85,024 trips and 75,076 payments, which match the build summary in `docs/evidence/local-gold/build-summary.md`.
- The forecast comes from the model described in `docs/ml-model-card.md`.
