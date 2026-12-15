# UrbanPulse on Azure

![CI](https://github.com/SaurabhNikam095/urbanpulse-azure-lakehouse/actions/workflows/ci.yml/badge.svg)

A real-time and batch lakehouse for ride-hailing analytics, built on Microsoft Azure and fed by simulated Pune ride data (no real people's data is used).

> **Status:** The cloud build was done during a 28-day Azure window (26 Oct to 22 Nov 2026). That Azure subscription has since expired, so the cloud environment is no longer available. Everything below is labelled as **built on Azure**, **local** or **not demonstrated**, and every number comes from a recorded run. Evidence is in [docs/evidence](docs/evidence) and [docs/DAILY_LOG.md](docs/DAILY_LOG.md).

## What this project is

An end-to-end data engineering project: a streaming and batch Medallion lakehouse (Bronze, Silver, Gold) with data contracts, change data capture (CDC) with SCD Type 2, late-data handling, quarantine, PII hashing, infrastructure as code and CI.

## Architecture

![Architecture](docs/diagrams/architecture.png)

Simulators and PostgreSQL CDC feed Azure Event Hubs (Kafka API, Avro Schema Registry). Streaming jobs land raw events in a Bronze Delta table on ADLS Gen2. Databricks builds Silver (validation, deduplication, watermark, PII hashing, quarantine, SCD Type 2) and dbt builds the Gold star schema.

## What was built and what it proves

| Capability | Status | Where to see it |
|---|---|---|
| Simulators for trips, GPS and payments with chaos injection (duplicates, late events, bad records) and a manifest | Built, tested locally | `simulators/`, `tests/` |
| Avro data contracts (trip v1 and v2, GPS, payment) validated in CI | Built, CI green | `schemas/`, `scripts/validate_schemas.py`, `.github/workflows/` |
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

**Measured numbers:** 168 automated tests passing locally; 3,255 events sent with 0 server errors; 2,211 Bronze rows with 2,211 distinct offsets after a restart.
In the local fault demo (seed 42), all 144 injected duplicates were removed and all 53 injected bad records were quarantined, with none slipping through.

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
- Lineage and monitoring alerts, and throughput, latency and cost benchmarks
- Partitioning and OPTIMIZE tuning
- A continuously running stream: only bounded runs (`availableNow`) were completed; a continuous trigger stopped within seconds and the cause was not found

- [Runbook](docs/runbook.md)
- [Benchmarks](docs/benchmarks.md)
- [ADR-005: PostgreSQL for CDC in local Docker](docs/adr/005-local-postgresql-for-cdc.md)
"A local pipeline benchmark is in docs/benchmarks.md."

## Known limitations

- PostgreSQL runs in local Docker, because Azure Database for PostgreSQL was not available in Central India (`SkuNotAvailable`).
- The vCPU quota was 4 in Central India, so Databricks ran a single 4-core node.
- Event Hubs retention was 1 day, so Bronze on ADLS is the replay source.
- One CDC create event (`DRV-0002`) is missing from Bronze; the cause is unproven.
- The PII salt lives in a Databricks secret scope, not Key Vault.

## Technology

| Area | Tools |
|---|---|
| Streaming | Azure Event Hubs (Kafka API), Schema Registry (Avro), Debezium, Kafka Connect |
| Storage and processing | ADLS Gen2, Delta Lake, Azure Databricks (PySpark), Unity Catalog |
| Modelling | dbt (dbt-databricks) |
| Quality | pytest, data-quality gates, dbt tests |
| DevOps | Terraform, GitHub Actions, pre-commit, gitleaks, Docker |
| Language | Python 3.11, SQL |

## Run it locally

Cloud parts need an Azure subscription. The simulators, schema checks and tests run on any machine:

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest
python -m simulators.trip_simulator
```

## Repository structure

- `simulators/`: trip, GPS and payment generators, chaos injection
- `schemas/`: Avro data contracts
- `ingestion/`: producer, Bronze parser, Silver logic, PII hashing, SCD Type 2
- `databricks/`: Bronze stream, Silver batch, SCD2 and quality-gate jobs
- `dbt/`: Gold models, tests and exposure
- `quality/`: data-quality gates
- `docker/cdc/`: PostgreSQL and Debezium setup for CDC
- `infra/terraform/`: infrastructure as code
- `scripts/`: helper scripts (schema registration, validation, CDC)
- `tests/`: unit tests
- `docs/`: decision records, evidence, diagrams, daily log

## Documentation

- [Architecture decision records](docs/adr)
- [Bronze restart test](docs/bronze-restart-test.md)
- [Week 1 summary (PDF)](docs/UrbanPulse_Week1_Summary.pdf)
- [Daily log](docs/DAILY_LOG.md)

## Next (local, no cloud needed)

An ML surge model tracked in MLflow and Power BI dashboards, both built from locally generated data and labelled as such; plus benchmarks, a runbook and a final write-up.

## Author

Saurabh Nikam | [GitHub](https://github.com/SaurabhNikam095) | [LinkedIn](https://www.linkedin.com/in/saurabh-nikam-ds)
