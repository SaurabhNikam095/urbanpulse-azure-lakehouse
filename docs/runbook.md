# Runbook

How the UrbanPulse environment was deployed, run, recovered and torn down. The original Azure subscription has expired, so these are the steps to rebuild it with a new one. Read the script help (`--help`) for the exact arguments of each script.

## Safety rules

- Set a budget with alerts before creating anything.
- Never commit secrets, subscription or tenant IDs, tokens or Terraform state. Use environment variables, Key Vault or the Databricks secret scope. Never run `git add .`; add files by name.
- Review `terraform plan` and approve each `apply` and `destroy` on purpose.
- Stop compute when idle, and tag every resource.

## Environment variables

Set them in the terminal for each session (they disappear when the terminal closes). Read secrets with `Read-Host` so they are not pasted into history.

| Variable | Used for |
|---|---|
| `TF_VAR_storage_account_name`, `TF_VAR_workspace_url`, `TF_VAR_access_connector_id` | Terraform root for the Databricks cluster |
| `TF_VAR_node_type_id` | Cluster node type (a 4-vCPU size, `Standard_D4ds_v5` worked) |
| `DATABRICKS_HOST`, `DATABRICKS_HTTP_PATH`, `DATABRICKS_TOKEN` | dbt connection (`dbt/profiles.yml` reads them) |
| `URBANPULSE_PII_SALT` | Salt for hashing phone and email locally |
| `PG_PASSWORD`, `EH_CONN` | PostgreSQL and the Event Hubs connection string for the CDC containers |

## Deploy (in this order)

1. `az login`, and select the subscription.
2. In `infra/terraform`: `terraform init`, `terraform plan`, then `terraform apply` for the resource group, ADLS Gen2, Key Vault, Event Hubs and the Databricks workspace.
3. Register the Avro schemas with `scripts/register_schemas.py`. Register trip v1 before v2.
4. Store the Event Hubs connection string in the Databricks secret scope with `scripts/set_databricks_secret.py`. The PII salt goes in the same scope (key `pii-salt`).
5. In `infra/terraform/databricks_cluster` (its own local state): `terraform apply` for the cluster, the storage credential and the external locations.

Registering schemas and storing the secret must be repeated whenever the Event Hubs namespace is recreated.

## Run

1. Send data: `ingestion/producer.py` (use the dry-run option first and keep the maximum-events guard on). A new run needs a new run prefix so IDs do not repeat.
2. Land it in Bronze with the notebook `databricks/bronze_stream.py`, as bounded runs. Keep the checkpoint path stable.
3. Build Silver with `databricks/silver_batch.py`, then the SCD Type 2 dimensions with `databricks/silver_scd2.py`.
4. Build Gold with dbt: `dbt run` and `dbt test` in `dbt/`.
5. Check quality with `databricks/quality_gates.py`.
6. After editing a repo notebook, import it again in Databricks and run only the newest copy.

Event Hubs keeps data for 1 day, so land data in Bronze in the same sitting. Bronze is the replay source.

## CDC (Docker)

- Start: in `docker/cdc`, `docker compose up -d --no-recreate`. Never use `down -v`, which deletes the database volume.
- Reload `PG_PASSWORD` from the stopped container and `EH_CONN` from Azure before starting.
- After a fresh Event Hubs namespace, run `scripts/register_debezium.py` again, because the connector offsets are lost with the old namespace.
- Watch the replication slot lag while Connect is down. WAL grows until the connector returns, so restart it or drop an unused slot.

## Recover

| Problem | Action |
|---|---|
| A streaming run stopped in the middle | Run it again with the same checkpoint path |
| A bug in Silver or Gold | Fix it and rebuild both from Bronze (the local fault demo shows the idea: same raw input, same counts) |
| Duplicate or late records | Silver removes duplicates and stores late records in `late_arrivals` (ADR-002) |
| Quarantine grows | Read the reason codes in the quarantine table before changing any rule |
| Terraform apply fails | `az account show`, check unique names, quota and node type availability |
| A cluster will not start | Check the vCPU quota (4 in Central India) and try another node type |

## Tear down

1. Export anything needed (samples, screenshots) first.
2. `terraform destroy` in `infra/terraform/databricks_cluster`, then in `infra/terraform`. Read the list of resources before approving.
3. Run `az resource list` for the resource group, and check that the Databricks managed resource group is gone.
4. Stop the Docker containers.
5. Check cost reports.

## Local checks (no cloud)

```
pytest
ruff check .
python -m scripts.validate_schemas
python -m scripts.local_fault_demo
python -m scripts.benchmark_local
```
