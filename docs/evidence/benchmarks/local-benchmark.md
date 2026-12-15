# Local benchmark

**Local run on a laptop, not an Azure benchmark.** Pure-Python simulators, chaos injection, Bronze validation (Avro) and Silver processing, one process.

- Run at (UTC): 2026-12-15T07:23:32+00:00
- Machine: Windows-10-10.0.26300-SP0, 12 logical CPUs, Python 3.11.9
- Settings: seed 42, 3000 trips, 100 drivers, 60 GPS ticks; median of 3 runs

| Stage | Records | Median seconds | Records per second |
|---|---|---|---|
| generate | 20079 | 0.347 | 57,919 |
| chaos | 20480 | 0.021 | 963,579 |
| bronze | 20480 | 0.470 | 43,593 |
| silver | 20288 | 0.097 | 209,856 |

Bronze plus Silver together: 36,153 records per second. All four stages: 0.93 seconds.

These numbers describe single-process Python on this machine. They do not predict Event Hubs or Databricks throughput.
