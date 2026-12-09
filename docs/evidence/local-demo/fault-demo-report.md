# Local fault demo report

**Local run, not a cloud run.** Pure-Python Bronze and Silver code on a laptop.

- Run at (UTC): 2026-12-09T06:33:45+00:00
- Settings: seed 42, 1000 trips, 50 drivers, 40 GPS ticks
- Allowed lateness (watermark): 300 seconds

## 1. Baseline reconciliation

Raw = Quarantined + Silver + Late stored + Duplicates removed.

| Stream | Raw | Quarantined | Silver | Late stored | Duplicates removed | Injected duplicates | Injected late | Conserved | Duplicates match |
|---|---|---|---|---|---|---|---|---|---|
| trips | 3918 | 36 | 3755 | 48 | 79 | 79 | 97 | yes | yes |
| gps | 2045 | 11 | 1957 | 32 | 45 | 45 | 55 | yes | yes |
| payments | 913 | 6 | 874 | 13 | 20 | 20 | 29 | yes | yes |

Late stored is smaller than injected late, because delays of 60 to 300 seconds stay inside the 300-second watermark and only longer delays are stored as late.

## 2. Bad records: injected vs quarantined

| Stream | Bad kind | Injected | Quarantined | Slipped into Silver |
|---|---|---|---|---|
| trips | invalid_latitude | 13 | 13 | 0 |
| trips | negative_fare | 9 | 9 | 0 |
| trips | null_coordinates | 6 | 6 | 0 |
| trips | unknown_event_type | 8 | 8 | 0 |
| gps | invalid_latitude | 2 | 2 | 0 |
| gps | negative_speed | 2 | 2 | 0 |
| gps | null_coordinates | 4 | 4 | 0 |
| gps | unknown_status | 3 | 3 | 0 |
| payments | missing_trip_id | 2 | 2 | 0 |
| payments | negative_amount | 2 | 2 | 0 |
| payments | unknown_method | 2 | 2 | 0 |

All injected bad records quarantined and none slipped through: trips yes, gps yes, payments yes.

## 3. Deliberate bug

The trips dedupe key was changed to ignore `event_type`, so different events of the same trip look like duplicates.

| Stream | Raw | Quarantined | Silver | Late stored | Duplicates removed | Injected duplicates | Injected late | Conserved | Duplicates match |
|---|---|---|---|---|---|---|---|---|---|
| trips | 3918 | 36 | 991 | 9 | 2882 | 79 | 97 | yes | NO |
| gps | 2045 | 11 | 1957 | 32 | 45 | 45 | 55 | yes | yes |
| payments | 913 | 6 | 874 | 13 | 20 | 20 | 29 | yes | yes |

Bug detected by the reconciliation: yes.

## 4. Replay from the same raw files

The bug was removed and Bronze and Silver were re-run from the same raw files.

| Stream | Raw | Quarantined | Silver | Late stored | Duplicates removed | Injected duplicates | Injected late | Conserved | Duplicates match |
|---|---|---|---|---|---|---|---|---|---|
| trips | 3918 | 36 | 3755 | 48 | 79 | 79 | 97 | yes | yes |
| gps | 2045 | 11 | 1957 | 32 | 45 | 45 | 55 | yes | yes |
| payments | 913 | 6 | 874 | 13 | 20 | 20 | 29 | yes | yes |

- Counts match the baseline: yes
- Raw files unchanged (SHA-256 before and after): yes

**Overall: PASS**
