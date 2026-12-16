# Engineering handoff

## Status on 16 December 2026

See [recovery verification](#recovery-verification) for the latest SG totals and local GPS results. The earlier sections document successive stages. See [research notes](RESEARCH.md) for limitations and future performance work.

## Pilot evidence

The owner changed a Xiaomi Smart Band 9 Pro from the Chinese configuration to Global firmware. Mi Fitness Global on Android now synchronizes in the Vietnam region. Changing the application region left the historical China data outside the Global view. The project starts from two owner-provided Xiaomi data exports. Changing firmware or resetting the band again is outside this work.

**The live pilot succeeded.** The owner ran the original Windows build 0.6.1. It reported the following line.

```text
RESULT VERIFIED_RAW UNCONFIRMED
```

The original tool submitted one historical sleep record. It then read back exactly one matching raw record and the owner confirmed that the session appeared in the app. This is the strongest evidence available. There was no durable event log for that execution. No personal session date, account ID or device serial is needed to continue.

| Observation | Confidence and limits |
|---|---|
| Owner can authorize the SG flow locally | Confirmed for one login. Future challenges may expire or need more verification. |
| Historical sleep with segments reached the app | Confirmed for one record. Preserve the session and do not replay it. |
| Global server acknowledged the exact expected Boolean | Unconfirmed. The response had code zero but did not return the exact Boolean the client checks. |
| Additional sleep, steps, heart rate and other measurements | Pending per-type verification. Their timestamps and conflicts need independent checks. |
| Workout summaries and routes | Untested. Summaries and route files have different contracts. |
| Automatic daily totals, rollbacks, idempotent retries and throughput | Unknown. Do not depend on any of them. |

## How the pieces fit together

1. The planner reads two snapshots and classifies local rows. Its batch IDs and simulated acknowledgements are local artifacts.
2. The pilot uses a separate selection and reconciliation path. The SDK login runs locally. Live reads must match SG evidence before any possible write.
3. The pilot stores its reservation under the current OS user. Moving the project does not move that reservation. Switching to another machine removes that local protection.
4. The new project wrapper adds logs, a deliberate live-mode prompt, offline tasks and unified tests. Separate batch modes use the same authentication and require approval for each displayed scope.

## Previous versions

| Stage | Contribution retained |
|---|---|
| 0.3–0.4 | Archive comparison, SQLite checkpoints, simulated batches and Global APK data model |
| 0.5 | Anchor checks and cautious selection of one sleep interval |
| 0.6 | One-record cloud pilot and read-back |
| 0.6.1 | Responsive QR UI, sign-in in the background, cancellation and a browser option |
| Developer snapshot | Shared offline runner, VS Code tasks, local redacted events and tests |
| [0.7.0](VERSIONS.md) | First tagged batch and GPS baseline, English interface, offline version command and research notes |

## Observed batch result

On 16 December 2026, the owner authorized a scope of 91 additional sleep records in the local console. The run checked the previous pilot and SG anchors, held one remote conflict and completed with 91 reservations and 91 exact independent raw read-backs. The response flag was unconfirmed in all 91 cases. No record was retried. Only the original pilot had owner-confirmed app visibility at this point. The metrics preflight found 115,795 eligible point samples after applying the confirmed offset policy. One initial sample could not be verified during the first run. A later read across a wider window found the exact record. It was never resent. The relative contributions of time elapsed and window size remain unknown. Seven additional samples matched independent SG reads, bringing the total to eight verified examples. This supports further bounded checks and does not establish app display or aggregate behavior.

### Verification before the supplementary workflow

The metrics run verified a group of 50 after the eight samples. The following request for 100 records returned an error. Independent SG reads did not establish their presence. All 100 stayed reserved through the regular and supplementary workflows. The owner approved a new scope with a maximum of 50 points per request. A connection interruption stopped that run after 10,638 exact read-backs. A later run completed 104,999 more across 2,338 groups. It returned exit code 3 because of the earlier 100 held receipts. No new group was left pending.

| Original candidate group | Candidates | Exact independent SG matches | Pending or excluded |
|---|---:|---:|---:|
| Numeric points in the approved workflow | 115,795 | 115,695 | 100 |
| Other raw fitness candidates outside that workflow, excluding sleep | 3,339 | 0 | 3,339 |
| Sleep including the earlier pilot | 118 | 92 | 26 |
| Workout summaries | 21 | 0 | 21 |
| Total | 119,273 | 115,787 | 3,486 |

The counts include only planner candidates. The 26 remaining sleep records include one conflicting SG window. No route files or aggregates were submitted. Both SQLite ledgers passed a read-only consistency check. Unique receipt counts were 115,795 for numeric points and 91 for the new sleep records. The prior pilot remains separate. No inference about final app display or calculated daily totals follows from these cloud checks.

### Supplementary verification

A separate SG scan found 21 nonoverlapping workout summaries. The owner approved one example followed by the remaining 20. Each summary matched an independent SG read including source, category, time and canonical JSON. No route files were requested. These checks establish cloud persistence and do not verify GPS maps or app display.

Of 26 outstanding sleep candidates, 19 shared a wake day with another session and two overlapped. Of the five checked on SG, two had conflicting evidence and three more matched exact read-back after approval. Total confirmed sleep records reached 95 including the original pilot. Four supplemental measurement examples and 1,803 additional measurements matched SG reads. The first supplementary run therefore confirmed 1,807 numeric points, 21 workouts and three sleep sessions. Across both workflows this brought the verified count to 117,618. The earlier 100 unresolved reservations are excluded from the supplementary workflow.

The final intensity run verified a separate sample and 1,531 further activity markers. The supplementary numeric ledger contained 3,339 unique verified entries. No measurements were synthesized. The original 100 reservations were still unresolved at this stage. The sleep exclusions comprise 19 shared wake days, two overlapping intervals and two sessions with conflicting SG evidence.

| Family | Original candidates | Verified by independent SG read | Unresolved or held |
|---|---:|---:|---:|
| Measurements excluding sleep | 119,134 | 119,034 | 100 |
| Sleep including original pilot | 118 | 95 | 23 |
| Workout summaries | 21 | 21 | 0 |
| Total | 119,273 | 119,150 | 123 |

All five batch ledgers passed SQLite quick checks in read-only mode. They contained 119,249 unique receipt keys across the five databases, including 119,149 verified and 100 reserved. The original pilot is counted separately. These results describe the original candidate set only. They do not include previously excluded source rows, aggregates, route files or legacy tables. The 21 workout summaries have no separately migrated GPS tracks.

## Recovery verification

The owner authorized read-only China GPS recovery and a new local approval for the earlier 100-point transaction. Both SG reads located the controls and found all 100 points absent. After approval, four requests of 25 points each produced ambiguous acknowledgements. Independent SG reads matched all 100 records. The five original ledgers passed SQLite quick checks and contained 119,249 unique verified receipt identities and zero unresolved reservations. The 100 additional manual receipts link to one original transaction and four new transactions. They count as evidence for existing identities, never as extra records.

Including the original pilot, 119,250 of 119,273 candidates matched SG reads (99.981%). This covers 119,134 measurements, 95 sleep sessions and all 21 workout summaries. Of the 23 held sleep sessions, 11 returned a nearby daily report and 12 had empty SG checks. The latter still require source conflict resolution. The recovery run skipped all 23 and reported exit code 3.

The China reader matched all 21 original workout summaries. Seven corresponding file references had keys. All seven decrypted and produced validated local GPX files and a private offline viewer. The SG lookup returned no keyed attachment for the 21 references. This read-only GPS recovery preceded the separate attachment trial. File lookup results alone do not establish whether any of the other 14 workouts recorded GPS at the time.

## GPS attachment trial

The owner approved a single missing route on 16 December 2026. One of the seven recovered China files was submitted independently of the summary. A fresh SG download decrypted to the exact original binary and the workout summary still matched. The one-slot receipt in sg-gps.sqlite passed an integrity check and joins to one verified workout receipt. The attachment is separate from the 119,273 candidate count. The owner confirmed the route rendered in the original workout in Mi Fitness Global, then authorized a separate run for six other files. See [GPS results](GPS-RESEARCH.md#live-pilot-on-16-december-2026).

### Subsequent GPS run

All six remaining attachments matched independent SG downloads after approval. Including the rechecked pilot, the GPS ledger contains seven verified attachments for seven distinct existing workouts. No further GPS submission is pending. These are attachments to the existing 21 summaries. They do not increase the original candidate count. The phone display of the later six routes remains unconfirmed. See [subsequent GPS results](GPS-RESEARCH.md#subsequent-six-files).

## Current implementation

The [batch workflow](BATCH-PLAN.md) now has offline simulation, a separate SG comparison and an interactive sleep import and a separately authorized numeric sample and group workflow. Synthetic tests cover the prior pilot, conflicts, separate-process locking, partial results, recovery and exact read-back. Real sleep uploads require the local owner to approve the displayed scope each time. The pilot mode still requires explicit confirmation. Its launcher is now named `PILOT.cmd`. Earlier implementation notes describe the original handoff.

Keep metrics without verified time evidence and aggregate writes on hold. Keep the original GPS pilot receipt and all six subsequent attachment receipts in sg-gps.sqlite. Expanding live eligibility requires independent per-family verification. The documented scope is direct Mi Fitness restoration.
