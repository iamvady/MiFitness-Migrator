# Research notes and open questions

[Project overview](../README.md) · [Data model](DATA.md) · [Protocol evidence](EVIDENCE.md) · [GPS findings](GPS-RESEARCH.md)

## What has actually worked?

One owner migrated history after changing a **Xiaomi Smart Band 9 Pro** from the China configuration to Global firmware. The records came from the owner's exports. The project does not flash devices. The live result applies to one account, one device and one pair of exports.

| Dimension | Tested case | What remains unknown |
|---|---|---|
| Device registry | Active `miwear.watch.n67cn` and `miwear.watch.n67gl` entries with matching account and source IDs | Other models, including the standard Band 9, and devices whose source ID changes |
| Region | China `c3` to Singapore `sgp2` | Reverse transfers, other regions and account changes |
| Time | Explicit source offsets where available. The owner confirmed UTC+7 for missing values in this pair | Travel, daylight saving changes and missing offsets in other archives |
| Environment | Windows, Python 3.14 for the offline suite, Mi Fitness Global on Android for display checks | End-to-end operation on other platforms or with future service versions |
| Service behavior | Independent reads matched individual records and seven original GPS files | Daily totals, derived scores, downstream synchronization and all phone views |

The project uses unofficial interfaces. The [Global app analysis](EVIDENCE.md) describes a particular build. Static field names and passing synthetic tests cannot establish what a live server accepts today.

## How to interpret the results

The denominator is the set of unique candidates selected from the original exports. See [row classification](DATA.md) for omissions, existing matches and conflicts. A successful response alone never establishes a match. The [handoff](HANDOFF.md#recovery-verification) describes how the final counts were reconciled.

- **Sleep** — 95 of 118 candidates matched. Of the 23 held sessions, 19 shared a wake day, two overlapped and two had conflicting target evidence. An empty target query cannot resolve an ambiguous source. Keep these cases separate until a rule can distinguish a legitimate second session from a competing version.
- **Workouts** — All 21 summaries matched. Seven had retrievable GPS files in China. Downloads from Singapore decrypted to the same bytes as the originals. The owner saw the first map in the original workout. The other six maps have server verification only. The remaining 14 summaries had no retrievable keyed file in this lookup. Their original recording status is unknown.
- **GPS formats** — Local GPX files and the offline viewer are for inspection. The attachment workflow uses the original binary and a verified existing workout. Importing a track into the app's My Routes library is a separate operation. This project has no evidence that a library import repairs a historical workout.
- **Measurements** — All 119,134 selected measurements matched after reconciliation. A 100-point request failed during the original run. After independent absence checks and separate approval, four groups of 25 matched on read-back. This observation does not establish a universal server limit. Keep the original receipts alongside the recovery evidence and count each identity once.

## Runtime and possible improvements

**Runtime has not been optimized.** There is no reproducible end-to-end benchmark or reliable ETA. Network latency, the number of metric/day combinations, pagination and the time before a write becomes readable all affect elapsed time.

| Phase | Current cost | Next experiment |
|---|---|---|
| Offline planning | Opening encrypted archives, parsing CSV and JSON, computing identities and comparing snapshots | Measure each phase with synthetic archives of increasing size. Compare cold and resumed runs, peak memory and database size |
| Live comparison | Paced requests and complete page reads, sometimes for adjacent days | Count pages and repeated windows in a fake transport. Investigate reuse of immutable local parsing results |
| Numeric upload | At most 50 points of one metric and local day per request. Sparse days leave groups partially filled | Measure actual group occupancy with synthetic timestamps. Keep the live cap until separate evidence supports a change |
| Verification | Several write paths wait 2, 6 and 12 seconds before successive checks, stopping once verified | Simulate immediate, delayed, partial and permanently ambiguous reads. Measure how much time is spent waiting |
| GPS | Separate lookups, downloads, validation and an independent download after upload | Profile local parsing and comparison with generated tracks and no real coordinates |

The offline batch simulator can group 500 records. That value has no bearing on the live request size. A useful first benchmark would compare the same synthetic workload across revisions and report elapsed time, total requests, page counts, verified counts and held counts. Exclude payloads, IDs, timestamps, URLs and coordinates from diagnostics. Keep timings separate from any wait for human approval.

Reject a speedup if it changes a decision, bypasses a fresh target check, accepts a partial page sequence or permits a second write after an interrupted request. Keep a single writer, durable reservations and independent verification. There is no verified rollback.

## Investigating another device

1. Run the [offline suite](DEVELOPMENT.md) on a clean checkout. Describe the model, region pair and app version without including account or device identifiers.
2. Inspect the registry relationship privately. The active source checks in [migrate.py](../app/migrate.py) and [check_global.py](../app/check_global.py) are specific to the tested pair. Stop on mismatched accounts, changed source identities or ambiguous registries. Never edit the exports to make them pass.
3. Reproduce the differences with invented records. Include wrong owners, duplicate keys, conflicting content, missing offsets, crossing midnight, interrupted writes and restart. Compare original epochs and normalized content.
4. Document each proposed family separately. Distinguish static observations, simulated results, independent cloud reads and confirmation in the phone app. Any live experiment needs a separate review and explicit approval from the data owner.

## Reporting a finding

Include the revision, OS, Python version, model name, region codes, command name, sanitized reason code and the smallest synthetic reproduction. Describe expected and observed behavior. Do not post exports, screenshots of the account or login flow, terminal captures, raw logs, health records, GPX files, route pages, signed URLs, cookies, passwords or receipt databases. Git ignore rules only affect untracked files.
