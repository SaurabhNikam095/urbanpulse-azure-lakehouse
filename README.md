# UrbanPulse on Azure

![CI](https://github.com/SaurabhNikam095/urbanpulse-azure-lakehouse/actions/workflows/ci.yml/badge.svg)

A real-time and batch lakehouse for ride-hailing analytics, built on Microsoft Azure and fed by simulated Pune ride data (no real people's data is used).

> **Status:** The cloud build was done during a 28-day Azure window (26 Oct to 22 Nov 2026). That Azure subscription has since expired, so the cloud environment is no longer available. Everything below is labelled as **built on Azure**, **local** or **not demonstrated**, and every number comes from a recorded run. Evidence is in [docs/evidence](docs/evidence) and [docs/DAILY_LOG.md](docs/DAILY_LOG.md).

## What this project is

An end-to-end data engineering project: a streaming and batch Medallion lakehouse (Bronze, Silver, Gold) with data contracts, change data capture (CDC) with SCD Type 2, late-data handling, quarantine, PII hashing, infrastructure as code and CI. After the cloud window ended, a local layer was added on synthetic data: a fault-injection demo, a demand forecast model and a Power BI report.

## Architecture

![Architecture](docs/diagrams/architecture.png)

Simulators and PostgreSQL CDC feed Azure Event Hubs (Kafka API, Avro Schema Registry). Streaming jobs land raw events in a Bronze Delta table on ADLS Gen2. Databricks builds Silver (validation, deduplication, watermark, PII hashing, quarantine, SCD Type 2) and dbt builds the Gold star schema. The local layer reuses the same chaos, Bronze and Silver code to build local Gold tables for the forecast model and the dashboards.

## What was built and what it proves

| Capability | Status | Where to see it |
|---|---|---|
| Simulators for trips, GPS and payments with chaos injection (duplicates, late events, bad records) and a manifest | Built, tested locally | `simulators/`, `tests/` |
| Avro data contracts (trip v1 and v2, GPS, payment) validated in CI, plus a backward-compatibility check with tests that must fail | Built, CI green | `schemas/`, `scripts/validate_schemas.py`, `tests/test_schema_compat.py`, [docs/schema-compatibility-demo.md](docs/schema-compatibility-demo.md) |
| Event Hubs ingestion through the Kafka API with schema registry and dead-letter hub: 3,255 events sent, 0 server errors | Built on Azure | `ingestion/producer.py`, [docs/evidence/day-09](docs/evidence/day-09) |
| Bronze Delta table with raw payload, topic, partition and offset; restart test: 2,211 rows with 2,211 distinct offsets (no loss, no duplicate writes) | Built on Azure | [docs/bronze-restart-test.md](docs/bronze-restart-test.md), [docs/evidence/day-11](docs/evidence/day-11) |
| CDC from PostgreSQL with Debezium into Event Hubs, and a failure drill (stop the connector, change rows, restart, changes catch up) | Built (PostgreSQL in local Docker, Event Hubs on Azure) | [docs/cdc-day12-evidence.txt](docs/cdc-day12-evidence.txt), [docs/cdc-day13-drill-evidence.txt](docs/cdc-day13-drill-evidence.txt) |
| Silver batch job: validation with reason codes, deduplication, 300-second watermark, late records stored, phone and email hashed, reconciliation Bronze = Silver + late + quarantine + duplicates | Built on Azure (Databricks) | `databricks/silver_batch.py`, [docs/evidence/day-15](docs/evidence/day-15) |
| SCD Type 2 for drivers and riders (idempotent re-run) | Logic tested locally; run on Databricks | `ingestion/scd2.py`, `databricks/silver_scd2.py`, [docs/evidence/day-13](docs/evidence/day-13) |
| Gold layer in dbt: 7 models with tests and an exposure | Built on Azure (Databricks) | `dbt/` |
| Data-quality gates with thresholds | Built, tested locally; run on Databricks | `quality/gates.py`, `databricks/quality_gates.py` |
| Infrastructure as code (resource group, ADLS Gen2, Key Vault, Event Hubs, Databricks) | Applied on Azure | `infra/terraform/`, [docs/evidence/day-08](docs/evidence/day-08) |
| CI (lint, tests, schema validation) and pre-commit secret scanning | Built | `.github/workflows/`, `.pre-commit-config.yaml` |
| Architecture decision records | Written | [docs/adr](docs/adr) |
| Local fault demo: injected duplicates, late events and bad records reconciled against the chaos manifest; a deliberate bug is detected; replay from the same raw files matches | Built, tested locally (not a cloud run) | `scripts/local_fault_demo.py`, [docs/local-fault-demo.md](docs/local-fault-demo.md), [docs/evidence/local-demo](docs/evidence/local-demo) |
| Local Gold build: 7 tables from synthetic Pune demand through the real chaos, Bronze and Silver code; all 14,148 injected duplicates removed and all 7,321 injected bad records quarantined | Built, tested locally (synthetic data) | `ml/local_gold.py`, [docs/evidence/local-gold](docs/evidence/local-gold) |
| 15-minute demand forecast per zone with a surge recommendation (gradient boosting, time-based split, three baselines, MLflow tracking) | Built, tested locally (synthetic data) | `ml/train_surge_model.py`, [docs/ml-model-card.md](docs/ml-model-card.md), [docs/evidence/ml](docs/evidence/ml) |
| Power BI report with three pages (Ops, Finance, Executive) on the local Gold tables and the forecast | Built locally (synthetic data) | [docs/powerbi-guide.md](docs/powerbi-guide.md), [docs/evidence/powerbi](docs/evidence/powerbi) |
| Local pipeline benchmark: Bronze validation plus Silver processing in one Python process | Measured locally | `scripts/benchmark_local.py`, [docs/benchmarks.md](docs/benchmarks.md) |

**Measured numbers:** 185 automated tests passing locally; 3,255 events sent to Event Hubs with 0 server errors; 2,211 Bronze rows with 2,211 distinct offsets after a restart.

On synthetic data, the demand forecast has 27% lower RMSE than a "same as the last window" baseline and 3.4% lower than a zone-and-hour average, with about the same MAE as the zone-and-hour average (see the [model card](docs/ml-model-card.md)). In one Python process on the author's laptop, Bronze validation plus Silver processing handled about 36,000 records per second (local benchmark, not an Azure figure).

Silver reconciliation from the cloud run (Bronze = Silver + late + quarantine + duplicates):

| Stream | Bronze | Silver | Late | Quarantine | Duplicates |
|---|---|---|---|---|---|
| trips | 575 | 220 | 171 | 0 | 184 |
| gps | 1,505 | 1,471 | 18 | 0 | 16 |
| payments | 131 | 59 | 23 | 0 | 49 |

The duplicate and late counts for trips and payments are **not** the injected fault rates. That Bronze table holds two simulator runs that reused the same IDs, which has since been fixed with run-prefixed IDs. The quarantine was empty on this data, so the validation rules are proven by unit tests and the local fault demo, not by a cloud run.

## Not demonstrated

These were planned or designed but are not shown as working, and nothing in this repository claims otherwise:

- Orchestration with Azure Data Factory (designed in [ADR-004](docs/adr/004-orchestration.md), not deployed) and a 30-day backfill
- Lineage and monitoring alerts, and throughput, latency and cost benchmarks on Azure
- Partitioning and OPTIMIZE tuning
- A continuously running stream: only bounded runs (`availableNow`) were completed; a continuous trigger stopped within seconds and the cause was not found

## Known limitations

- PostgreSQL runs in local Docker, because Azure Database for PostgreSQL was not available in Central India (`SkuNotAvailable`). See [ADR-005](docs/adr/005-local-postgresql-for-cdc.md).
- The vCPU quota was 4 in Central India, so Databricks ran a single 4-core node.
- Event Hubs retention was 1 day, so Bronze on ADLS is the replay source.
- One CDC create event (`DRV-0002`) is missing from Bronze; the cause is unproven.
- The PII salt lives in a Databricks secret scope, not Key Vault.
- The demand pattern behind the forecast model and the dashboards is synthetic, written for this project. Those results show that the pipeline works, not how accurate a model would be on real Pune data.

## Technology

| Area | Tools |
|---|---|
| Streaming | Azure Event Hubs (Kafka API), Schema Registry (Avro), Debezium, Kafka Connect |
| Storage and processing | ADLS Gen2, Delta Lake, Azure Databricks (PySpark), Unity Catalog |
| Modelling | dbt (dbt-databricks) |
| Machine learning | scikit-learn, MLflow |
| BI | Power BI |
| Quality | pytest, data-quality gates, dbt tests |
| DevOps | Terraform, GitHub Actions, pre-commit, gitleaks, Docker |
| Language | Python 3.11, SQL |

## Run it locally

Cloud parts need an Azure subscription. The simulators, schema checks, local demos and tests run on any machine:

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest
python -m scripts.validate_schemas
python -m scripts.local_fault_demo
python -m scripts.benchmark_local
```

The forecast model and the Power BI data need the extra packages:

```
pip install -r requirements-ml.txt
python -m ml.local_gold
python -m ml.train_surge_model
```

## Repository structure

- `simulators/`: trip, GPS and payment generators, chaos injection
- `schemas/`: Avro data contracts
- `ingestion/`: producer, Bronze parser, Silver logic, PII hashing, SCD Type 2
- `databricks/`: Bronze stream, Silver batch, SCD2 and quality-gate jobs
- `dbt/`: Gold models, tests and exposure
- `quality/`: data-quality gates
- `ml/`: synthetic demand, local Gold build, surge demand model
- `docker/cdc/`: PostgreSQL and Debezium setup for CDC
- `infra/terraform/`: infrastructure as code
- `scripts/`: helper scripts (schema registration and validation, CDC, local demo, benchmark)
- `tests/`: unit tests
- `docs/`: decision records, evidence, diagrams, guides, daily log

## Documentation

- [Architecture decision records](docs/adr), including [ADR-005: PostgreSQL for CDC in local Docker](docs/adr/005-local-postgresql-for-cdc.md)
- [Runbook](docs/runbook.md)
- [Benchmarks](docs/benchmarks.md)
- [Bronze restart test](docs/bronze-restart-test.md)
- [Local fault demo](docs/local-fault-demo.md)
- [Schema compatibility demo](docs/schema-compatibility-demo.md)
- [Surge model card](docs/ml-model-card.md)
- [Power BI guide](docs/powerbi-guide.md)
- [Week 1 summary (PDF)](docs/UrbanPulse_Week1_Summary.pdf)
- [Daily log](docs/DAILY_LOG.md)

## Next

A short demo video and a final project write-up. The Azure subscription has expired, so no further cloud work is planned.

## Author

Saurabh Nikam | [GitHub](https://github.com/SaurabhNikam095) | [LinkedIn](https://www.linkedin.com/in/saurabh-nikam-ds)
