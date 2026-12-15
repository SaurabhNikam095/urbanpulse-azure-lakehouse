# Benchmarks

Only numbers that were measured are listed here, with the place where each was measured. Anything not measured is listed at the end, and nothing is estimated.

## Measured on Azure (Central India, during the 28-day window)

| Measurement | Value | Source |
|---|---|---|
| Events sent to Event Hubs in one test run | 3,255 events (trips 564, GPS 2,534, payments 129, dead-letter 28), 0 server errors | Day 9, [docs/evidence/day-09](evidence/day-09) |
| Events sent versus Bronze rows (first Databricks run) | 750 sent, 745 landed in Bronze; the 5 dead-letter events are not streamed to Bronze | Day 10, [docs/evidence/day-10](evidence/day-10) |
| Restart test | 2,211 Bronze rows with 2,211 distinct (topic, partition, offset) after stopping and restarting on the same checkpoint | [docs/bronze-restart-test.md](bronze-restart-test.md) |
| Replication slot lag while the connector was stopped | 28 kB, and the changes caught up after the restart | [docs/cdc-day13-drill-evidence.txt](cdc-day13-drill-evidence.txt) |
| Silver reconciliation on the cloud run | Bronze = Silver + late + quarantine + duplicates for trips, GPS and payments | [docs/evidence/day-15](evidence/day-15) |

Environment: Azure Event Hubs Standard with 2 throughput units, Azure Databricks single-node cluster (`Standard_D4ds_v5`, 4 vCPUs), a 4-vCPU quota in Central India.

## Measured locally on the author's laptop

| Measurement | Value | Source |
|---|---|---|
| Throughput of the simulators, chaos injection, Bronze validation and Silver processing in one Python process | See the generated report | [docs/evidence/benchmarks/local-benchmark.md](evidence/benchmarks/local-benchmark.md), made by `python -m scripts.benchmark_local` |
| Surge model training run time | About 14 to 16 seconds per run | MLflow run list (durations 13.5 s and 15.8 s) |

Laptop: AMD Ryzen 5 5600H, 8 GB RAM, Windows. The local numbers are single-process Python. They say nothing about Event Hubs or Databricks throughput.

## Not measured

- End-to-end latency on Azure (event time to a queryable Gold row)
- Sustained throughput on Azure, and the cost of a session
- Effect of Delta `OPTIMIZE`, partitioning and Spark tuning
- A 30-day backfill

The Azure subscription ended before these were measured, so they are listed as not demonstrated in the README.
