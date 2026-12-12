# Power BI guide: Ops, Finance and Executive dashboards

**Synthetic data, local files.** Put the words "Synthetic data" in the subtitle of every page.

## 1. Create the data

```
python -m ml.local_gold
python -m ml.train_surge_model
```

This writes CSV files to `data\local_gold\` and `data\ml\predictions.csv`. There are no phone numbers or emails in any of them.

## 2. Load the files

In Power BI Desktop choose **Get data, Text/CSV** and load:

| File | Power BI table name |
|---|---|
| `data\local_gold\dim_zone.csv` | dim_zone |
| `data\local_gold\dim_date.csv` | dim_date |
| `data\local_gold\fact_trips.csv` | fact_trips |
| `data\local_gold\fact_payments.csv` | fact_payments |
| `data\local_gold\mart_daily_revenue.csv` | mart_daily_revenue |
| `data\local_gold\mart_payment_methods.csv` | mart_payment_methods |
| `data\ml\predictions.csv` | predictions |

In Power Query check the types: timestamps (`requested_at`, `paid_at`, `window_start`, `target_window`) as Date/Time, `date` as Date, fares and amounts as Decimal number.

## 3. Relationships (Model view)

| From (many) | To (one) |
|---|---|
| fact_trips[pickup_zone_id] | dim_zone[zone_id] |
| predictions[zone_id] | dim_zone[zone_id] |
| fact_trips[request_date] | dim_date[date] |
| fact_payments[paid_date] | dim_date[date] |

Add two calculated columns first:

```
request_date = DATE(YEAR(fact_trips[requested_at]), MONTH(fact_trips[requested_at]), DAY(fact_trips[requested_at]))
paid_date = DATE(YEAR(fact_payments[paid_at]), MONTH(fact_payments[paid_at]), DAY(fact_payments[paid_at]))
```

## 4. Measures

```
Trips = COUNTROWS(fact_trips)
Completed Trips = CALCULATE(COUNTROWS(fact_trips), fact_trips[status] = "completed")
Cancelled Trips = CALCULATE(COUNTROWS(fact_trips), fact_trips[status] = "cancelled")
Cancellation Rate = DIVIDE([Cancelled Trips], [Completed Trips] + [Cancelled Trips])
Revenue = CALCULATE(SUM(fact_trips[fare]), fact_trips[status] = "completed")
Avg Fare = DIVIDE([Revenue], [Completed Trips])
Avg Wait (min) = DIVIDE(AVERAGE(fact_trips[wait_seconds]), 60)
Payments = COUNTROWS(fact_payments)
Payment Success Rate = DIVIDE(CALCULATE(COUNTROWS(fact_payments), fact_payments[status] = "SUCCESS"), [Payments])
Predicted Demand = SUM(predictions[predicted_requests])
Actual Demand = SUM(predictions[actual_requests])
Forecast MAE = AVERAGEX(predictions, ABS(predictions[predicted_requests] - predictions[actual_requests]))
High Surge Zones = CALCULATE(DISTINCTCOUNT(predictions[zone_id]), predictions[predicted_band] = "high")
```

## 5. Page layouts

**Ops (real-time view, forecast data)**
- Slicers: date and hour of `predictions[target_window]`
- Map (or a scatter chart if Bing maps are blocked): `dim_zone` latitude and longitude, bubble size = Predicted Demand, colour = `predicted_band`
- Line chart: Actual Demand and Predicted Demand by `target_window`, filtered to one zone chosen from a slicer
- Table: top 10 zones by Predicted Demand with `idle_supply` and `recommended_multiplier`
- Cards: High Surge Zones, Forecast MAE

**Finance (daily view)**
- Cards: Revenue, Completed Trips, Avg Fare, Payment Success Rate
- Column chart: Revenue by date (`mart_daily_revenue`)
- Line chart: Cancellation Rate by date
- Stacked bar: payments by method, split by status (`fact_payments`)

**Executive (weekly KPIs)**
- Cards: Trips, Revenue, Cancellation Rate, Avg Wait (min)
- Line chart: Trips by date, with the weekend flag from `dim_date` as a legend
- Card: Forecast MAE, and a text box with the baseline MAE copied from `docs/evidence/ml/model-results.md`

## 6. Evidence

Take one screenshot per page and save them as `docs\evidence\powerbi\ops.png`, `finance.png` and `executive.png`. Do not commit the `.pbix` file: it is large, and the pre-commit hook blocks files over 1 MB.
