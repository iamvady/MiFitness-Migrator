# Export model and reconciliation

## Inputs

The paired archives represent two snapshots for the same Xiaomi account. In this case the active source had the same SID across both registries. Its model changed from `miwear.watch.n67cn` to `miwear.watch.n67gl`. A UID is an account identifier. A SID identifies a data source. A client phone identifier has a different purpose. Never interchange them.

Both exports contained the same July 2025 data-copy guide. It explains exported columns. It does not define a general restore operation, server conflict rules or a guaranteed upload contract. Files are matched by suffix within the ZIP, without extracting attachments. The planner reads UTF-8 CSV, accepts a BOM and expects Unix seconds.

| File suffix | Use |
|---|---|
| `hlth_center_data_source.csv` | Match active source through Uid, Sid, Model, Status |
| `hlth_center_fitness_data.csv` | Raw measurements using Uid, Sid, Key, Time, Value, UpdateTime |
| `hlth_center_sport_record.csv` | Workout summaries with Category |
| `hlth_center_aggregated_fitness_data.csv` | Summary rows with Tag. Inspect only. |
| `hlth_center_sport_track_data.csv` | Optional index using Uid, Did and Time. Never fetch signed track links automatically. |

## Counts from the original pair

These totals are specific to the historical exports. They are useful for regression checks and must never become hard-coded acceptance criteria for another user or a new snapshot.

| Group | China rows | Original Singapore rows | Local candidates |
|---|---:|---:|---:|
| Raw fitness | 529,136 | 15 | 119,252 |
| Workout summaries | 21 | 0 | 21 |
| Aggregates | 1,613 | 0 | 0 |
| Total across those three tables | 530,770 | 15 | 119,273 |

The raw classifier held 409,848 records for excluded metrics, 33 sleep summaries without segment arrays, and two rows from another source. One record was already present. For aggregates, eight were held and 1,605 had other source IDs. Seven indexed route references and 220 legacy rows are outside the candidate total. The archive did not supply the route coordinates through those references. A later, separately authorized China lookup provided seven GPS files. Their validated points are available locally in GPX format and do not increase the SG count.

| Candidate family | Count |
|---|---:|
| Heart rate | 66,187 |
| Calories | 37,797 |
| Steps | 11,626 |
| Intensity | 1,532 |
| Valid standing | 1,493 |
| Single heart rate | 149 |
| Vitality | 147 |
| Resting heart rate | 137 |
| Sleep with segments | 118 |
| Training load | 30 |
| Stress and single stress | 20 |
| SpO2 and single SpO2 | 16 |
| Workout summaries | 21 |

For the subsequent imports and observed read-back totals, see [recovery verification](HANDOFF.md#recovery-verification). Reprocessing these ZIPs alone always reflects the historical snapshots.

## Identity, payload and time

- The local comparison key is `[kind, UID, SID, key, category_or_tag, time]`. A normalized JSON digest detects matching content with different object property order. The planner preserves the original Value string for serialization. UpdateTime is metadata.
- Same local key with different content is a conflict. A new UpdateTime alone does not authorize an overwrite. Local identity is a conservative heuristic. Xiaomi's internal conflict rules are unknown.
- Keep epoch seconds unchanged. For the sampled sleep and sport records, the JSON field `timezone` was 28. The APK model represents quarter hours, so the offset is 28 × 900 = 25,200 seconds. This provides no geographic zone name.
- All 118 candidate sleeps and 21 workouts have an offset. The other **119,134** candidates lack this evidence. Do not infer their historical offset from the user's present country. The owner subsequently selected UTC+7 for missing offsets on this specific pair. The local plan stores the rule separately and keeps the original epoch and Value intact. Other pairs require separate evidence. A travel period can be handled via explicit offline ranges.
- Use the wake date only for the pilot's display and day checks. A session may cross midnight. Compare the entire interval as well as its wake day, including other sources. For the sampled workout summaries, outer Time equaled start_time.
- Local batching used 1,000 rows per simulated batch with separate tables, giving 120 fitness batches and one sport batch. These numbers say nothing about server capacity.

## Important validation gap

The general planner is less strict than the pilot. In particular, it checks for a sleep array but does not guarantee that every array is nonempty, isolated and complete. The pilot requires a nonempty list, a consistent wake time, an acceptable interval and a known offset. A batch writer must explicitly revalidate each row. Reject duplicate JSON keys, unexpected types, timestamps in milliseconds, non-finite numbers, malformed CSV, ambiguous registries and incomplete reads before accepting a candidate for live use.
