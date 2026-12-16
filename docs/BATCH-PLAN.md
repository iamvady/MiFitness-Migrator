# Batch migration plan

## Implemented workflow

The offline runner processes both original archives in memory. It classifies all rows and counts each unique planner candidate once. Simulated state and real SG attempts are separate. The CLI fake starts from the exported SG data, which can predate the pilot. Tests inject newer data. Only a live comparison can establish the current SG state.

- Use `run.py batch` for offline counts. Add `--simulate` to simulate additions and `--resume` to retain the local ledger. Repeat `--group` for sleep, heart_rate or steps. The optional start and end arguments are UTC epoch seconds with an exclusive end, applied to the outer timestamp. Groups are ordered by metric, timestamp and identity. Each simulated group has up to 500 records.
- Synthetic point samples require matching integer time, positive integer bpm or nonnegative integer steps. Sleep needs a consistent interval up to 24 hours and a nonempty array of nonempty segment objects. Hold incomplete sessions, interval overlaps, same local wake days, ambiguous matches and nearby sleep summaries. Keep the original epoch and compare canonical JSON including the original time fields.
- The simulated policy accepts integer quarter hours from -48 through 56, including zero. For a missing offset, an optional repeatable `--offset START END QUARTERS` rule must cover the entire interval. Overlapping rules are rejected. An invalid or contradictory explicit offset stays held. The owner confirmed UTC+7 for missing offsets in the current pair. The local offsets.sqlite stores a digest of the ordered archives and planner version. The batch draft puts 25,200 seconds in zone_offset for fitness rows with no timezone, including held types. Explicit zero and other valid offsets survive unchanged. Explicit ranges take precedence over the pair rule. A new pair defaults to holding missing offsets. The live sleep path still requires the original timezone field. Confirming an offset provides no evidence of server acceptance for other families.
- Offline SQLite binds the pair, policy version and scope. It keeps digest-based decisions, reason codes, attempts, transaction IDs and an opaque fake destination. It commits reservations before simulated additions and checks independent reads after each group. Unresolved attempts prevent new reservations. Leave state files private.
- The separate compare command uses authenticated GET requests to the SG raw and daily paths. It checks the account, region, matched source, original anchors and an exact read of the previous pilot. It allows up to eight pages per query and 1,500 GETs per run. The original pilot budget remains unchanged.
- The import command checks all locally qualified sleep windows before prompting. Its current bound is 150 sessions, each at least seven days before the last marker, with explicit UTC+7 and no source or target overlap. It requires the original pair and an exact pilot match. Each authorized request carries one sleep session. The separate metrics workflow below handles point samples. Workouts use their own subsequent approval and summary checks. Aggregates and route files remain excluded. A current scan, explicit count confirmation, durable reservation and exact read-back are required. A new run checks earlier reservations before any new write.
- Under the current user's local state directory, MiFitnessBatch/offline.sqlite is simulated and MiFitnessBatch/sg-sleep.sqlite holds real attempt receipts. The latter binds the input pair and keeps an opaque digest of the approved scope. Keep it and the original MiFitness06 locks. Never clear either to force a restart. Hashes remain sensitive.

## Numeric measurement workflow

The metrics command uses the same two original archives and account evidence. It selects historical raw points with a supported numeric field, matching integer time and no interval or segment ambiguity. It requires the original source, a time before the last marker, no source collision and explicit UTC+7 or an owner-confirmed rule for missing offsets. Measurements without a supported shape remain held. The command waits for the sleep writer to exit and blocks on any unresolved sleep receipt.

It checks the SG anchors and the known historical sleep before proposing one absent example per eligible family. Each example requires local approval as part of the displayed set. An exact independent read of the raw content, SID and timestamp qualifies that family. Any returned offset must agree. An exact cloud match does not establish app display, daily totals or workout semantics. The owner should check the dates on the phone.

The second confirmation covers an upper bound of 120,000 points. Batches contain at most 50 records of one family on one Vietnam calendar day. The reader prechecks each window across all sources, skips existing records, holds conflicts and checks the anchors every 20 groups. Point queries cover the selected Vietnam day and the preceding day. A missing prior reservation prompts one wider read that includes the following day. Verification still requires the exact original second, source and canonical content. The standard metrics workflow never resubmits a reservation. It allows eight pages per query and 12,000 GETs per run. These are local limits. No throughput guarantee follows from the static APK evidence.

The private sg-points.sqlite database stores opaque identifiers, digests, scope approvals, sample flags, transaction IDs and reservation states. Each group is durably reserved before one POST. Read-back marks only exact records verified. Any failure or incomplete read stops the run. On restart, the workflow checks prior samples and pending reservations before taking new work. Never delete a receipt to force a repeat.

## Original design and future extensions

The earlier pilot demonstrated one sleep record. Extend the project by proving restart behavior with a fake destination before considering further live operations. Preserve the current single-record boundary while developing.

## Milestone 1 — offline reconciliation

Build a new offline module that consumes the existing planner's classified candidates and an injected reader. Implement a fake reader first. Start with synthetic sleep, heart-rate and step records. Use a fake remote store with a record present only after the target snapshot was exported.

1. Validate each candidate against a per-type schema and a documented time policy. Keep unsupported or ambiguous rows in a review queue. Distinguish a missing offset from a zero offset.
2. Compare the full intended identity and normalized content. Match the successful pilot even if the original target ZIP predates it. Hold any overlapping or conflicting record. Do not merge or replace content.
3. Build a deterministic selection by group and time window. Keep verified, already-present, policy-held, conflict, unresolved and eligible counts separate. Account for every input exactly once.
4. Implement a restartable local ledger with an exclusive writer and atomic transactions. Keep raw content, tokens and credentials out of the ledger. Separate it from the existing plaintext planner database. Store the ledger only in an owner-local directory.
5. Add `test_batch.py` and an offline preview that reports counts only. The milestone is complete when two sequential simulated runs produce the same final set without duplicate additions, including after a partial success and simulated crash.

### Suggested ledger fields

| Field | Use |
|---|---|
| Source and target snapshot fingerprints | Refuse accidental reuse with another pair |
| Policy version and selected scope | Detect changes to offsets, type selection or normalization |
| Opaque per-record identity and content digest | Reconcile candidates without writing raw measurements to logs |
| State, attempt number and transaction ID | Distinguish reservation, request uncertainty and verification |
| Verification outcome and reason code | Support review without storing response bodies |

Treat hashes as sensitive linkable data. Never publish them. Local diagnostic logs should hold only event names and counts.

## Milestone 2 — read-only comparison

After the owner chooses a live comparison, use a distinct, GET-only mode. Recheck UID, source SID, region and anchors before reading historical windows. Refuse truncated or ambiguous pages. Verify supported time boundaries with known examples. Keep workout, raw fitness and daily-summary reads separate. Never interpret missing fields or an empty response from an unverified region as proof that data is absent.

The legacy pilot has a small fixed read budget. Do not silently increase it. Design bounded pagination for each supported data type and expose partial results. A read-only run must not link a mutating HTTP method into its control flow.

## Milestone 3 — bounded live migration with per-run approval

Before sending, show the owner the target region, data families, date range, missing offsets, counts, exclusions and absence of a verified rollback. Record explicit approval for that scope. Do not assume the prior sleep pilot grants bulk permission.

- Begin with confirmed record shapes. Add each new family only after a small, independently verified example. Workouts need separate summary checks. Keep the summary importer independent of route files. GPS file access is limited to the separately authorized recovery and route workflows. Never invent route points.
- Default to holding rows whose offset is absent. For historical periods where the owner can confirm the offset, record the chosen policy by date range and keep the original epoch untouched. Include travel and local-midnight tests.
- Reserve before transmission. Make the receipt durable. Verify persisted content independently of the response flag. Reconcile partial success record by record. Do not repeat unresolved writes after a timeout, crash or expired login.
- Stop on account drift, source mismatch, rate limiting, malformed responses, incomplete paging or verification failure. Keep unresolved items visible. Only resume after reconciling them.
- Verify several dates in Mi Fitness after sync. Keep aggregates on hold unless their semantics are independently established. The prior pilot appeared without manually uploading a second daily report.

## Test matrix

| Scenario | Expected outcome |
|---|---|
| Original SG ZIP stale, pilot visible live | Existing pilot skipped |
| Same key and timestamp, different JSON | Conflict, no write |
| Reordered JSON keys | Same canonical content |
| Missing offset, ambiguous travel day | Held unless covered by a confirmed rule |
| Session crossing midnight or overlapping another SID | Evaluate whole interval and hold conflicts |
| Cursor loop, missing page or invalid units | Incomplete read, no write |
| Crash after reservation, before response | Unresolved until read-only reconciliation |
| Partial success within a group | Only exact matches become verified |
| Two simultaneous processes | Single writer, no duplicate reservations |
| Credentials or GPS-like fields in injected errors | No sensitive text in logs |
| Second run on an already migrated target | Zero new records |

### Recovery after a point request

Use `run.py metrics --review` to read prior sample and pending point receipts against SG. This mode may mark exact matches in the local database and has no cloud write step. Unknown outcomes, partial reads or changed samples stop the normal migration. Preserve every reservation.

When the owner explicitly selects a separate scope, `run.py metrics --isolate` can propose only never-reserved points after complete reconciliation of every pending group and an exact match for every required sample. It requires new count approval. Pending keys remain permanently excluded from the isolation workflow. A failed sample, invalid page, wrong account or drift stops the run. Exit 3 means unresolved receipts remain. A batch size of 50 is a conservative local choice based on an observed successful request. The API limit is unknown.

If the first metrics GET fails with a connection error before returning any response, the reader can request the first page again with a fresh signature after 3, 12 and 30 seconds. The cap is 12 reconnections per run within the existing GET budget. TLS errors, API rejections, cursor failures and all POST requests are excluded. The single-record pilot remains unchanged.

## Supplementary workflow

The offline remainder command classifies the original pair against the existing sleep and point receipts. Even unverified point reservations are excluded. The console reports totals and the local log uses only fixed schema counters. The live finish workflow has independent sport, sleep and extra phases. The review option reads SG and may update local evidence without any upload.

The workout reader uses separate SG summary windows and a 500-GET ceiling. The writer sends exactly one original sport summary at a time, preserving its category, source, epoch and JSON. It verifies start and end, duration, UTC+7, absence of embedded location payloads, and overlap across sources. It requires an independently verified example before proposing the rest. It makes no detail, file, track or GPS requests.

The subsequent sleep scan considers pre-marker sessions outside the original pilot selection. Duplicate wake days, overlaps, incomplete rows, previous attempts, the known pilot and daily conflicts stay excluded. The additional metric workflow checks original numeric JSON without inventing measurements. Standing intervals require a matching start and a bounded end. An intensity marker may contain only a matching integer time. No inferred fields are added inside Value. All families require type-specific checks and independent samples. Each affected family retains its original Value, with the offset in external metadata.

Keep sg-workouts.sqlite, sg-sleep-extra.sqlite and sg-extra.sqlite in MiFitnessBatch alongside existing receipts. Never remove them to force a new attempt.

## Owner-authorized recovery

The owner expanded the scope to China workout attachments and a separate manual review of the earlier 100-point transaction. Normal metrics and isolation modes continue to exclude reserved keys. The recovery mode requires the same archive binding, verified original controls and a single original non-sample transaction of exactly 100 records. All pending keys must belong to one metric and local day. Two complete SG reads must agree, with previously verified records of the same day and family as controls. Any discrepancy stays held. An exact match updates local verification only.

The interactive prompt covers a maximum of 100 individually identified points in groups of up to 25. After approval, repeat SG markers and both reads before each group. Commit one new row per identity to the manual table in sg-points.sqlite before dispatch. Preserve the original transaction, approval and payload digest. Reuse the ordinary point sender and independent read-back. Never issue another request for an identity in the manual table, even after a crash before transmission. A partial result stops the run. A later invocation requires fresh checks and new local approval for any untouched identities.

The remaining sleep scan is read-only and keeps same-day and overlap exclusions. GPS recovery requires an exact China summary for each original verified SG workout. Only the restricted file lookup and fresh HTTPS downloads from Xiaomi FDS are allowed. Use a separate client without account cookies for downloads. Verify the file header and point bounds, keep breaks longer than 60 seconds, and write only private local GPX files and a standalone HTML diagram. Never log file names, credentials, response content or coordinates. Review mode skips attachment downloads and has no mutation step.

## One GPS attachment trial

The owner subsequently authorized one original GPS attachment for an existing verified SG summary. The [route command](GPS-RESEARCH.md#single-attachment-workflow) has a separate one-slot ledger, review mode and local approval. Every earlier entry point retains its previous scope. A successful read-back for one attachment does not authorize any further upload.

## Six subsequent GPS attachments

After confirming the first map on the phone, the owner explicitly authorized the remaining six China GPS files for the same SG account and original workouts. The plural routes command requires a verified pilot, preserves its one-slot receipt and reconciles it via a fresh download. Each additional attempt has a separate row in the attachments table of sg-gps.sqlite. Reconcile all previous reservations before selecting a new scope. Limit that scope to six additional identities across runs and require a fresh local count approval after displaying the workout dates.

Before writing, compare both summaries, validate the original China file and require a keyless SG download link with an HTTP 404 response. Repeat the SG absence check and compare the object identity immediately before the reservation. Skip any identical file that appears during approval and stop on changed content. Reserve before the upload lookup, never retry a write, check each decrypted file and confirm that the summary stayed unchanged. Stop on an incomplete or ambiguous result. The review flag restricts this command to remote reads. No summary, statistics, My Routes entry or GPX export is submitted.
