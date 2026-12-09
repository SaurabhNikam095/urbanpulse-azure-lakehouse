# Local fault demo

This demo shows, on a laptop, how the Bronze and Silver code handles duplicates, late events and bad records. It is a **local run, not a cloud run**: it uses the pure-Python code in `ingestion/` and the simulators in `simulators/`, with no Azure services.

## What it does

`scripts/local_fault_demo.py` runs three phases from the same raw files:

1. **Baseline.** The simulators generate trips, GPS pings and payments. The chaos injector adds duplicates (about 2%), late events (about 3%) and bad records (about 1%), and writes a manifest of exactly what it injected. The raw events are saved as files, then parsed by Bronze (bad records go to quarantine with a reason) and processed by Silver (duplicates removed, a 300-second watermark, late records stored). Every count is reconciled against the manifest.
2. **Deliberate bug.** The trips dedupe key is changed so it ignores `event_type`, which makes different events of the same trip look like duplicates. The reconciliation must fail.
3. **Replay.** The bug is removed and Bronze and Silver run again from the **same raw files**. The counts must match the baseline, and the SHA-256 of each raw file must be unchanged, which shows the raw input is never edited.

## The checks

| Check | Meaning |
|---|---|
| Conserved | raw records = quarantined + Silver + late stored + duplicates removed |
| Duplicates match | duplicates removed by Silver = duplicates injected |
| Late within injected | late records stored is not more than late records injected (delays of 60 to 300 seconds stay inside the watermark, so fewer are stored) |
| Bad records caught | per kind, how many injected bad records were quarantined and how many slipped into Silver |

The first three must always hold. The "bad records caught" table is reported as it is, so a gap would show up as a finding and would not be hidden.

## Run it

```
python -m scripts.local_fault_demo
```

It prints the report and saves it to `docs/evidence/local-demo/fault-demo-report.md`, with the run time and settings. The tests are in `tests/test_local_fault_demo.py` and run with `pytest`.

## Limits

- The data is simulated and the run is local. It does not replace the cloud runs recorded in the README.
- The quarantine proof here is the missing piece from the Databricks run, where the quarantine table was empty.
- The streaming and Delta behaviour of the cloud jobs is not exercised; this covers the Python logic only.
