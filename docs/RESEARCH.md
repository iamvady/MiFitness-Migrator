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

## When a migration stops

Start with the [pinned release](VERSIONS.md) and reproduce the smallest failing case offline. Record the first step that differs. Keep the original exports, all receipts and any uncertain attempts untouched. A fresh checkout is useful for synthetic tests. It cannot recover a missing live reservation.

| Symptom | First place to investigate | Evidence to collect privately |
|---|---|---|
| The export pair is rejected | [Data model](DATA.md), [archive reader](../app/migrate.py) and [registry checks](../app/check_global.py) | Archive layout, field types and whether both active identities still agree |
| A date shifts or a sleep session is held | [Batch policy](BATCH-PLAN.md) and [selection code](../app/batch.py) | Epoch units, explicit offset units, wake-day grouping and interval overlap |
| A submission has an uncertain result | [Workflow](WORKFLOW.md) and [pilot recovery](PILOT.md) | Existing receipt state and the result of the relevant read-only comparison. Stop before another write |
| SG returns the workout but the phone cannot display its map | [GPS study](GPS-RESEARCH.md) and [route checks](../app/sg_route.py) | Summary match, attachment availability, independent byte comparison and app build. Check each separately |
| A newer app or device produces a different record shape | [Evidence register](EVIDENCE.md) and [field reference](../reference/global-contract.json) | A synthetic example of the changed shape, model name and build numbers |

If a read is partial, the account differs or the source is unclear, keep the record on hold. Do not change source IDs, discard a receipt or replay a request to see what happens. A read-only cloud check still requires the owner's account and consent.

### Reverse engineering a different Android APK

For a compatibility investigation, use a local copy of an app build you are authorized to inspect. Keep it outside the repository. Start with the Android app when investigating region selection, cloud serialization or the way a workout appears on the phone.

1. Record the app version, version code, distribution channel and SHA-256 of the package and base APK. If the package has splits, record which ones were present. Compare with the [examined sample](EVIDENCE.md#local-evidence). The installed phone build is a separate observation.
2. Compare the relevant region mapping and serialized field definitions with [global-contract.json](../reference/global-contract.json). Check field names, value types, units and whether a missing field differs from an explicit zero. For GPS, distinguish the workout summary from its associated file.
3. Record which findings came from static inspection. Class locations and byte offsets in the original notes apply to that build alone. A field in an APK does not prove that a server accepts it.
4. Express each difference as a failing synthetic test before changing a parser. Preserve the old fixture alongside the new one. Retain strict checks for unknown builds and ambiguous data.

### When a firmware BIN might help

Consider a **read-only, offline comparison** of a matching firmware `.bin` only if the discrepancy appears in data produced by the band itself. Examples include a changed record layout, an unfamiliar sampling unit or a GPS format that the current reader cannot classify. An app display error alone gives little reason to inspect firmware.

Use only an image you are authorized to examine. Record the exact model, hardware revision when known, firmware build, region and image hash. Compare documented format identifiers, field sizes and units against the app's interpretation and a generated fixture. If the image cannot be matched to the device or the format is unclear, mark the finding inconclusive. No flashing, patching or device changes are needed for this comparison.

Firmware analysis is a proposed research direction. This project has no verified firmware image for the original run. A firmware finding cannot establish cloud acceptance or reconstruct a missing route. Keep APKs, firmware images, proprietary code and personal data out of public reports. Share only version information, concise observations and invented test cases.

## Reporting a finding

Include the revision, OS, Python version, model name, region codes, command name, sanitized reason code and the smallest synthetic reproduction. Describe expected and observed behavior. Do not post exports, screenshots of the account or login flow, terminal captures, raw logs, health records, GPX files, route pages, signed URLs, cookies, passwords or receipt databases. Git ignore rules only affect untracked files.
