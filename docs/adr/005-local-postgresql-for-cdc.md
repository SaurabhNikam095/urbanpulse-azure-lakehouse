# ADR-005: PostgreSQL for CDC runs in local Docker

- **Status:** Accepted
- **Decided:** Day 12 of the project
- **Written:** after the project, from the daily log and the author's reports
- **Project:** UrbanPulse on Azure

## Context

[ADR-001](001-azure-stack.md) planned the operational database for change data capture (CDC) as Azure Database for PostgreSQL (Flexible Server) in Central India, with Debezium streaming its changes into Event Hubs.

On Day 12 the creation of the Azure PostgreSQL server failed with the error `SkuNotAvailable` in Central India. The project had a fixed 28-day Azure window, so the CDC work needed a way forward that did not depend on that service becoming available.

## Decision

Run the source database and the connector locally in Docker (`docker/cdc/docker-compose.yml`), and keep everything from Event Hubs onwards on Azure:

- PostgreSQL 16 with `wal_level=logical`, a publication `urbanpulse_cdc` and a replication slot `urbanpulse_slot`
- Kafka Connect with Debezium 3.2 and the PostgreSQL connector (`pgoutput`), writing to Azure Event Hubs
- All three tables (drivers, riders, promo_codes) rerouted into one `cdc` event hub, as decided in ADR-001
- WSL2 memory limited to 5 GB, so the 8 GB laptop stays usable

## Consequences

- **Kept:** the real CDC path. Insert, update and delete events (`op` c, u, d) reach Event Hubs, land in Bronze, and feed the SCD Type 2 dimensions. The failure drill (stop Connect, change rows, restart) worked and the changes caught up from the replication slot.
- **Lost:** a managed, cloud-hosted source database. The source is not highly available, and it depends on the author's laptop being on and the containers running.
- **Operations:** connector offsets are tied to the Event Hubs namespace, so after a namespace is recreated the connector must be registered again. The runbook describes the order.
- **Cost:** no database cost during the window.

## Alternatives

| Option | Status |
|---|---|
| A different SKU or tier of Azure PostgreSQL in Central India | The project log does not record whether this was tried. |
| A different Azure region for the database | The project log does not record whether this was tried. |
| Asking Azure support for access to the SKU or for more quota | The project log does not record whether this was tried. |
| Skipping CDC and simulating the changes in Python | Not chosen. Real CDC was kept, because it demonstrates the Debezium, replication slot and SCD Type 2 path end to end. |

## Related

- [ADR-001](001-azure-stack.md) (Event Hubs tier, Debezium reroute, region)
- `docs/cdc-day12-evidence.txt` and `docs/cdc-day13-drill-evidence.txt`
