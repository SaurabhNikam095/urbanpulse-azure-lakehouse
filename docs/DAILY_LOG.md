# Daily Log

## Day 1 - 26 Oct 2026
**Built:** Azure budget with cost alerts, GitHub repo, folder structure, .gitignore, .env.example, README skeleton.
**Broke:** Git commit email was still a placeholder; a multi-line PowerShell paste did not run.
**Learned:** Set the commit email to the GitHub noreply address; verify every command's output before moving on.
**Evidence:** docs/evidence/day-01/01-azure-budget-alerts.png
**Also done:** Python 3.11 venv, ruff, pytest, pre-commit hooks with gitleaks secret scanning.

## Day 2 - 27 Oct 2026
**Built:** ADR-001 (Event Hubs Standard with 2 throughput units, Debezium topic rerouting, Central India region) and a seeded trip simulator with lifecycle events and 16 unit tests.
**Broke:** The new files had no final newline, so the end-of-file hook blocked the first commit; re-staged and committed again.
**Learned:** Event Hubs Standard limits (10 event hubs per namespace, 25 schema versions); testing rules that must always hold over 1,000 random seeded trips.
**Evidence:** docs/adr/001-azure-stack.md and tests/test_trip_simulator.py (16 passed).


## Day 3 - 27 Oct 2026
**Built:** GPS ping simulator (500 drivers, 5-second pings), payment simulator (one per completed trip, synthetic PII phone numbers) and chaos injection (about 2% duplicates, 3% late events, 1% bad records) with a manifest; 30 new tests, 46 in total.
**Broke:** Downloaded files again had no final newline, so ruff format flagged them; fixed with ruff format.
**Learned:** Fault injection with a manifest to prove pipeline quality later; seeded generators make random rates testable; .gitattributes keeps line endings consistent.
**Evidence:** simulators/chaos.py and tests/test_chaos.py (46 passed).

## Day 4 - 28 Oct 2026
**Built:** Avro data contracts in schemas/ (trips v1 and v2 with a nullable surge_multiplier defaulting to 1.0, gps v1, payments v1), a validation script (scripts/validate_schemas.py) that checks the schemas parse, v2 reads v1 data and simulator output matches the schemas, and a GitHub Actions CI workflow that runs ruff, pytest and the schema checks.
**Broke:** One command failed locally and passed on re-run; repeated the test run to check for a flaky test.
**Learned:** Adding a field with a default keeps old and new data compatible; negative tests prove bad records are rejected; CI verifies every push outside my laptop.
**Evidence:** docs/evidence/day-04/01-github-actions-ci-green.png (CI #1 green, commit f6e4983).

## Day 5 - 28 Oct 2026
**Built:** Bronze parser (ingestion/bronze.py) with Avro schema checks plus value-range rules, ingestion metadata on good records and quarantine with a reason for bad ones; Silver logic (ingestion/silver.py) with dedupe on natural keys, a 300 second watermark and a late_arrivals table; ADR-002 for the late-data policy; 43 new tests, 99 in total.
**Broke:** A new file created in VS Code came with a folder of the same name; checked the layout with Get-ChildItem before committing.
**Learned:** Counting every input record into exactly one output (silver, late or duplicate) proves nothing is lost; schema checks and business-rule checks catch different bad records; a watermark decides what counts as too late.
**Evidence:** docs/adr/002-late-data-policy.md, tests/test_bronze.py and tests/test_silver.py (99 passed), docs/evidence/day-05/01-github-actions-ci-green (2).png (CI green).

## Day 6 - 31 Oct 2026
**Built:** PII hashing (ingestion/pii.py) using HMAC-SHA256 with a salt read from an environment variable, and SCD Type 2 logic (ingestion/scd2.py) for drivers and riders from Debezium-style CDC events; phone and email are hashed before they enter the dimension rows and row_hash is computed over the hashed values; a 13-event sample CDC file; 30 new tests, 129 in total.
**Broke:** CI failed on the first scd2 push because the sample CDC file had never been committed; the staged copy was stale after a hook edit, so I re-staged the file, committed it and CI went green.
**Learned:** Pseudonymization keeps joins working because the same input and salt give the same hash; updated_at is left out of row_hash so a no-change update is ignored; rebuilding each key's timeline makes duplicate and out-of-order events safe.
**Evidence:** tests/test_pii.py and tests/test_scd2.py (129 passed), CI #8 green (commit 60f429a).

## Day 7 - 31 Oct 2026
**Built:** ADR-003 (Azure Databricks as the Spark engine) and ADR-004 (Azure Data Factory for orchestration), closing the two open items in ADR-001; Terraform modules for the resource group, ADLS Gen2, Key Vault and Event Hubs (Standard, 2 throughput units) with a root configuration, written and validated only, with no apply.
**Broke:** A multi-line PowerShell command pasted without its first line left the terminal waiting at the continuation prompt, and the first ADR file had never been saved, so the rename failed; cancelled with Ctrl+C and created both ADR files again with the right names.
**Learned:** An ADR records a decision and its trade-offs; terraform validate checks a configuration without creating anything in Azure; the lock file pins the provider version for everyone, including CI.
**Evidence:** docs/adr/003-spark-engine.md, docs/adr/004-orchestration.md, infra/terraform/, docs/evidence/day-07/01-github-actions-ci-green.png (CI #11 green, commit 0e7d8e1).

## Day 8 - 31 Oct 2026
**Built:** First cloud day: applied the validated Terraform baseline to Azure (Central India) after pre-flight checks (budget alert, resource providers registered, globally unique names, Key Vault soft-delete retention of 7 days with purge protection off). Added the owner and phase tags to every taggable resource, reviewed the plan (10 to add, 0 to change, 0 to destroy) and applied it: resource group, ADLS Gen2 with bronze, silver and gold containers, Key Vault, and an Event Hubs Standard namespace (2 throughput units) with trips, gps and payments event hubs. No Databricks.
**Broke:** The three Azure resource providers were NotRegistered on the new subscription, so they were registered before planning. After the plan, git status showed tfplan as untracked rather than ignored, so a .gitignore rule was added and pushed before any evidence commit. az resource list showed 3 resources instead of 10 because it lists only top-level resources, not event hubs or storage containers; terraform state list confirmed all 10.
**Learned:** terraform plan -out saves the exact plan that apply runs; plan and state files hold sensitive values and must stay git-ignored; child resources (event hubs, containers) do not appear in az resource list; Event Hubs Standard is billed per throughput unit per hour, so the namespace costs money while it exists.
**Evidence:** docs/evidence/day-08/01-resource-group.png, docs/evidence/day-08/02-state-tags-eventhubs.png, infra/terraform/ (tags in main.tf), commit e6fe87f (.gitignore fix).

## Day 9 - 2 Nov 2026
**Built:** Added a dead-letter event hub and an Event Hubs Schema Registry group (urbanpulse, Avro, Backward compatibility) with Terraform (2 added, 0 changed, 0 destroyed). Granted my login the Schema Registry Contributor role on the namespace and registered the trip v1 and v2, gps and payment Avro schemas with scripts/register_schemas.py. Wrote ingestion/producer.py: it sends the simulator streams through the Event Hubs Kafka API as Avro with the registered schema id in a header, and routes records that fail the Bronze checks to the dead-letter topic; it has a dry-run mode and a max-events guard, and 6 new tests bring the total to 135. A test run delivered 3,255 events (trips 564, gps 2,534, payments 129, dead-letter 28) with 0 server errors. Then destroyed only the Event Hubs resources (6 destroyed) and kept the resource group, ADLS Gen2 and Key Vault.
**Broke:** The role name Schema Registry Contributor (Preview) no longer exists; the current name is Schema Registry Contributor. The first dry run at 250 trips and 20 ticks produced 11,386 events and the guard refused to send, so it was resized to 150 trips and 5 ticks. ruff flagged one line over 100 characters. PowerShell split -target=module.event_hubs at the dot, fixed by quoting the argument. The portal showed 6.51k incoming messages, twice the 3,255 of one run, in two bursts about 13 minutes apart, so the producer ran twice; nothing failed, and duplicates like this are what the Silver dedupe is for.
**Learned:** Event Hubs exposes a Kafka endpoint on Standard tier; Schema Registry data-plane actions need their own role that Owner does not include; a dead-letter topic keeps bad records for inspection instead of losing them; a targeted destroy removes only the messaging layer; at-least-once delivery can create duplicates.
**Evidence:** docs/evidence/day-09/01-schema-registry.png, 02-producer-run.png, 03-namespace-overview.png, 04-incoming-by-hub.png (gps 5.07k, trips 1.13k, payments 258, dead-letter 56 across both runs), commit df106e0 (producer), infra/terraform/modules/event_hubs/.


## Day 10 - 9 Nov 2026
**Built:** Streaming to Bronze. Terraform added an Azure Databricks Premium workspace, an access connector with a system-assigned managed identity and a Storage Blob Data Contributor role on the ADLS account (module infra/terraform/modules/databricks), plus a separate root (infra/terraform/databricks_cluster) with a single-node cluster (Standard_D4ds_v5, auto-terminate after 10 minutes, tagged), a Unity Catalog storage credential and an external location for the bronze container, so no keys are used. Re-applied Event Hubs (6 added), then re-registered the 4 Avro schemas. scripts/set_databricks_secret.py stores the Event Hubs connection string in a Databricks secret scope without printing it, and databricks/bronze_stream.py is a Structured Streaming job that reads the Kafka endpoint for trips, gps and payments and appends raw payload, headers, topic, partition, offset and ingest time to a Bronze Delta table with a fixed checkpoint path. A fresh batch of 750 events (trips 195, gps 502, payments 48, dead-letter 5) gave exactly 745 rows in Bronze, matching topic by topic.
**Broke:** The subscription allows only 4 vCPUs in Central India, so the cluster must be a single 4-core node. The first node type (Standard_D4ads_v7) failed with a restrictive-constraint stockout; Standard_D4ds_v5 worked through a node_type_id override. A transient Azure CLI token failure made register_schemas.py register trip v2 before v1, so the schema group was replaced and all four were registered again in order. The producer guard refused two oversized runs (--ticks scales GPS volume linearly, 500 ticks gave 250,000 events); --trips 50 --ticks 1 gave 750. Saved plans went stale and environment variables were lost in new terminals. Event Hubs retention is 1 day, so events sent earlier had expired and a fresh batch was sent.
**Learned:** Cluster quota and VM zone restrictions decide which node types are usable; Unity Catalog with an access connector gives keyless access to ADLS; a secret scope keeps credentials out of code; Structured Streaming checkpoints record processed offsets; a matching row count between source and Bronze proves the chain end to end; -replace resets a resource that cannot be edited in place.
**Evidence:** docs/evidence/day-10/01-bronze-counts.png (gps 502, trips 195, payments 48), docs/evidence/day-10/02-stream-dashboard.png, databricks/bronze_stream.py, scripts/set_databricks_secret.py, infra/terraform/modules/databricks/, infra/terraform/databricks_cluster/.


## Day 11 - 9 Nov 2026
**Built:** Bronze restart test (docs/bronze-restart-test.md). Added maxOffsetsPerTrigger = 100 to the Bronze job so a batch takes about 2.5 minutes and can be stopped in the middle. Baseline before the test was 745 rows (trips 195, gps 502, payments 48). Sent a new batch once with --seed 11 (trips 380, gps 1,003, payments 83 good events, 8 to dead-letter), started the stream, stopped it about 30 seconds later (1,596 rows, partway), then restarted it with the same checkpoint. Final Bronze count was 2,211 (trips 575, gps 1,505, payments 131), exactly the baseline plus the good events sent, and the 2,211 rows had 2,211 distinct (topic, partition, offset) values, so no loss and no duplicate writes. Then tore down the cloud compute: destroyed the cluster definition and all 6 Event Hubs resources, and kept the resource group, ADLS (Bronze table and checkpoints), Key Vault, the Databricks workspace and the access connector.
**Broke:** The dry run before the real send showed 11,386 events for the default settings and the max-events guard refused, then --ticks 500 gave 250,000 events because --ticks scales GPS volume linearly; the dry run with --trips 100 --ticks 2 gave 1,474. The stop was done with a clean stream.stop(), so a hard stop in the middle of a batch was not tested. Event Hubs keeps messages for 1 day, so the whole test was done in one sitting.
**Learned:** A checkpoint makes a restarted stream continue from the last committed batch; a micro-batch is committed as a unit, so a stop never leaves half a batch in Delta; reconciling the source count against Bronze rows and distinct offsets proves no loss and no duplicates; throttling the source with maxOffsetsPerTrigger makes a mid-run stop testable; destroying the hourly-billed resource first limits cost if a teardown fails halfway.
**Evidence:** docs/bronze-restart-test.md, docs/evidence/day-11/01-partial-count-after-stop.png, 02-final-counts-after-restart.png, 03-no-duplicates-check.png. Cost Management check for Days 10 and 11 is pending until the figures arrive.

## Days 12-13 : CDC with Debezium

**Built**
- Local PostgreSQL 16 (`wal_level=logical`) and Kafka Connect with Debezium 3.2 in Docker, streaming changes from `drivers`, `riders` and `promo_codes` into the single `cdc` event hub (topic reroute, ADR-002). Seeded 500 drivers, 1,000 riders, 20 promo codes.
- Verified create, update and delete events (`op` c, u, d) in Event Hubs (1,523 events on Day 12).
- Landed the `cdc` topic in Bronze. Reconciled: `cdc` = 1,525 rows, total 3,736 rows, and distinct (topic, partition, offset) equals the row count (no duplicates).
- Failure drill: stopped Debezium, updated 3 rows, restarted. The changes caught up from the replication slot with nothing re-sent by hand. Slot lag was 28 kB while Debezium was down.
- SCD2 on the captured driver events: 7 versions (3 current, 4 closed). Each of DRV-0001, DRV-0002 and DRV-0003 shows its old `idle` and new `busy` version, and DRV-9001 is closed by its delete.

**Broke**
- Azure PostgreSQL Flexible Server failed with `SkuNotAvailable` in Central India, so I switched to the local Docker fallback from the plan.
- The Databricks notebook copy still had the old topic list and checkpoint, and no `startingOffsets` (Spark defaults to `latest`), so the first runs skipped the events. Fixed with `earliest` and fresh checkpoints.
- One create event (DRV-0002) never reached Bronze. The hub's 1-day retention most likely expired it before it was landed (not proven). In the SCD2 demo its first version is rebuilt from the `before` image of its update and marked "(rebuilt)".

**Learned**
- Land data before retention expires: Bronze is the durable copy and Event Hubs only holds events temporarily.
- Verify at the sink: progress logs said "caught up" while Bronze had no new rows.
- A replication slot keeps changes safe while the connector is down.
- SCD2 history must use event time (`source.ts_ms`), not processing time.

**Evidence**
- `docs/cdc-day12-evidence.txt`, `docs/cdc-day13-drill-evidence.txt`, `docs/evidence/day-13/`

Teardown (2026-11-15): Event Hubs namespace and 5 hubs destroyed (7 resources), Databricks cluster terminated, containers stopped (data kept). Bronze holds 3,736 rows.


## Days 14-15 : Silver at scale

**Built**
- Day 14: git hygiene check passed (clean tree, no state, plan or env files tracked, tfstate ignored, secret scan done, tag v0.1.0 present). ADR-005 and the week 2 summary PDF were not done: skipped to save time, the PDF comes later.
- DRV-0002 check on Bronze `cdc` (3,736 rows in total, `cdc` = 1,525): creates are drivers 500, riders 1,000, promo_codes 20 = 1,520, plus 3 driver updates, 1 driver delete and 1 promo update = 1,525. DRV-0002's create event is absent (only its update landed). DRV-9001 is an extra create outside the seeded range, so the expected 1,519 was a miscount and 1,520 is correct.
- Terraform: new Unity Catalog external location `urbanpulse-silver` (plan and apply: 1 added, 0 changed, 0 destroyed), same credential as bronze. Created `pii-salt` in the Databricks secret scope without printing it.
- Silver (Databricks notebook, bounded run, reads Bronze only): decodes the Avro payloads with the schemas, validates ranges, dedupes on the ADR-002 keys, applies the 300 s watermark, hashes the payments phone and writes Delta tables to the silver container (trips, gps, payments, late_arrivals, quarantine). Reconciliation, Bronze = silver + late + quarantine + duplicates, holds for all three topics:
  - trips 575 = 220 + 171 + 0 + 184
  - gps 1,505 = 1,471 + 18 + 0 + 16
  - payments 131 = 59 + 23 + 0 + 49
  - quarantine is 0 on this data (rules not exercised on Databricks); `phone_hash` replaces the raw phone

**Broke**
- The first Silver write failed with an `fs.azure.account.key` error: only bronze had an external location. Fixed with the Terraform change above, with no storage key used.
- Terraform needed its `TF_VAR_*` variables and `az login` again (lost when the terminal closed). The notebook's Python session also reset once and lost its variables.
- Duplicate rates were about 32% (trips) and 37% (payments) against the 2% in ADR-002. Cause: Bronze holds two simulator runs landed on 09/11 (05:16 and 11:12-11:17) that reuse trip and payment IDs, so the dedupe key treats different events as duplicates. I did not check the simulator's run history. Decision: keep Silver as ADR-002 defines it. The duplicate and late counts are not the chaos rates.

**Learned**
- A reconciliation that balances proves nothing is lost or double counted, but not that the counts mean what you expect: compare them with the design.
- Business keys can repeat across runs, so deduping on them needs a run or batch ID.
- Unity Catalog needs an external location per container, and the account key is never the answer.
- A fixed random seed makes runs repeat the same IDs.

**Status (honest)**
- DRV-0002's create event is missing from Bronze and the cause is unknown: the retention idea from Day 13 is not proven. Everything else in `cdc` reconciles.
- Bounded runs only: no always-on stream and no latency numbers were measured.
- Still open from ADR-002: the job that reprocesses `late_arrivals`, and a bounded state size.

**Evidence:** `docs/evidence/day-15/01-silver-reconciliation.png`, `databricks/silver_batch.py`, `infra/terraform/databricks_cluster/unity_catalog.tf`.

## Days 16 : Silver at scale

**Built**
- Run-prefixed IDs in the simulators (`simulators/run_id.py`): `TRP-<run>-00000001` and `PAY-<run>-00000001`, so two simulator runs never reuse a trip or payment ID. Tests added. This affects new data only; old Bronze data keeps its colliding IDs.
- Re-ran `databricks/silver_batch.py` on the cluster from the repo file. Counts are identical to the notebook run and conserved: trips 575 = 220+171+0+184, gps 1,505 = 1,471+18+0+16, payments 131 = 59+23+0+49.
- Silver SCD2 dimensions (`databricks/silver_scd2.py`): decoded the Debezium JSON events from Bronze, hashed phone and email (HMAC-SHA256, salt from the `urbanpulse` secret scope), computed `row_hash`, and wrote `dim_driver` and `dim_rider` with Delta MERGE.
- Results: `dim_driver` has 504 versions (500 current, 4 closed) and `dim_rider` has 1,000 versions (all current). Reconciliation for drivers: 504 events + 1 rebuilt = 0 no-change + 1 delete + 504 versions. There are 0 overlapping validity windows, no key with more than one current row, and no raw phone or email column.
- Demo: DRV-0001 shows `idle` closing at 2026-11-13 15:52:05.273 and `busy` opening at the same instant, with the same `phone_hash` in both versions.

**Broke**
- `ruff` failed on `silver_batch.py` with 25 errors, because Databricks injects `spark` and `dbutils` and the notebook has imports in later cells. Fixed with a per-file ignore for `databricks/*.py` in `pyproject.toml`; the notebook itself was not changed.
- `NameError: run_id`: the body used `run_id` but the `__init__` signature did not declare it. Fixed by adding the parameter to both simulators.
- One driver's create event is missing from Bronze (the DRV-0002 open item, cause still unproven). Its first version is rebuilt from the `before` image of its first update and flagged `rebuilt_create`.

**Learned**
- A reconciliation must sum every output bucket: 505 events = 0 no-change + 1 delete + 504 versions written, so no CDC event disappears silently.
- Debezium events in Bronze are plain JSON, so the envelope (`op`, `before`, `after`, `source`) is decoded first and the row inside second.
- A delete is a tombstone: it closes the current version's validity window and adds no new version.
- Unique run-prefixed IDs are what make dedupe by business key safe.

**Evidence**
- `docs/evidence/day-16/` (reconciliation table and DRV-0001 history)

## Day 17
**Built**
- dbt Gold on Databricks (`dbt/`): `dim_driver` (SCD2), `dim_rider`, `dim_zone`, `dim_time`, `fact_trips`, `fact_payments` and `mart_daily_revenue`. All 7 models built from Silver in 58 seconds, with 29 data tests, two SCD2 integrity tests and an exposure for the daily revenue dashboard.
- Terraform: a Unity Catalog external location for the gold container (cost $0).
- Quality gates: `quality/gates.py` with thresholds (quarantine ≤ 2%, key nulls 0%, null fare ≤ 5%, duplicates 0%), 12 tests, and a Databricks notebook that fails the run on a breach. Result of the run: [passed / breached: write what it printed].

**Broke**
- A dbt test found a real bug in my `fact_trips`: one trip got a pickup zone that does not exist, because `max()` mixed coordinates from different events. Fixed by taking the coordinates from the earliest event.
- Access token errors: first an invalid token, then a missing `sql` scope. Fixed with a new token.
- PowerShell split `-target=databricks_external_location.gold` at the dot. Fixed by quoting the argument.

**Learned**
- A dbt test failure is a data finding. Read the test name and the row count before you change anything.
- A token can be valid and still lack a scope.
- A quality gate raises on a breach, so bad data stops the run.

**Evidence**
- `docs/evidence/day-17/` (dbt run and test output)
