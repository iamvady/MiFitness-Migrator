# Mi Fitness Migrator

**[v0.7.0](https://github.com/iamvady/MiFitness-Migrator/tree/v0.7.0)** · [Pinned versions and reproduction](docs/VERSIONS.md) · [Troubleshooting and reverse engineering](docs/RESEARCH.md#when-a-migration-stops)

An independent research project for restoring Mi Fitness history from **Mainland China (`c3`) to Singapore (`sgp2`)** after switching to Mi Fitness Global. It compares Xiaomi exports, checks for duplicates and conflicts, records each live attempt and verifies the result with a separate read.

**Tested successfully on one Xiaomi Smart Band 9 Pro only.** The code checks for specific device registry entries and the same account and source identity. Other models, region pairs and accounts are unverified. **Runtime has not been optimized.** Large histories can take a long time, especially when many small groups need separate network checks.

Start with the [research notes and open questions](docs/RESEARCH.md) for compatibility, performance and the evidence needed to investigate another device. This project is unaffiliated with Xiaomi and uses unofficial interfaces. It does not change band firmware.

## Results from the original migration

| Original candidates | Matched on Singapore | Held |
|---|---:|---:|
| Measurements | 119,134 / 119,134 | 0 |
| Sleep sessions | 95 / 118 | 23 |
| Workout summaries | 21 / 21 | 0 |
| **Total** | **119,250 / 119,273** | **23** |

These counts cover [selected candidates](docs/DATA.md) from one pair of exports. Independent cloud reads verified the matches. The 23 sleep sessions remain on hold because of shared wake days, overlaps or conflicting evidence. The owner confirmed the first restored sleep session in the Android app. Daily totals and other derived views remain unverified.

**GPS attachments are counted separately.** Seven of the 21 workouts had retrievable route files. All seven matched the original bytes after downloading and decrypting them from Singapore. The owner confirmed the first map inside its original workout. See the [GPS investigation](docs/GPS-RESEARCH.md) for the remaining display checks and the difference between summaries, original attachments and local GPX exports.

## Start offline

Use a private local checkout and Python 3.12 or newer. The pinned Windows test environment used Python 3.14.11. Runtime dependencies are bundled. No account, band, exports or package installation are needed to run the synthetic tests.

```powershell
py -3 -I -S -B -X utf8 run.py --version
py -3 -I -S -B -X utf8 run.py test
```

On Windows, `TEST.cmd` runs the same suite. Expect **144 tests** and `OK`. On Linux or macOS use `python3` in place of `py -3`. The live GPS implementation depends on Windows cryptography. Tk is required for the graphical QR window.

To inspect your own supported exports offline, put the two unopened, original ZIP files in `data/input/` without renaming them. Enter the shared ZIP password only at the local prompt.

```powershell
py -3 -I -S -B -X utf8 run.py batch
py -3 -I -S -B -X utf8 run.py batch --simulate --resume
```

The first command previews the snapshot comparison. The second keeps a separate simulation ledger across runs. Neither contacts Xiaomi. The Singapore snapshot may predate live changes. Missing time zones require evidence specific to the export pair. The original owner's UTC+7 choice does not carry over to a new pair.

## Before using live commands

**There is no verified rollback.** The live commands were built around the original migration. Several require an existing pilot, verified receipts and matching archive fingerprints. A clean checkout cannot reproduce that state. Never bypass a failed identity check, delete a receipt or rerun the completed pilot to test the software.

Read the [original Windows workflow](docs/WORKFLOW.md) before using a live command. Review the displayed scope and dates before entering any confirmation. If interrupted, preserve local state and reconcile with a fresh read before considering another submission. Keep archives, QR codes, credentials, databases, raw logs, GPS pages and GPX files private. Use synthetic examples in public issues.

## Choose the right entry point

| Entry | Input | Effect |
|---|---|---|
| `TEST.cmd` or `run.py` | Synthetic fixtures | Runs offline tests, including simulated cloud responses |
| `run.py routes` | Original pair, login and verified GPS pilot | Up to six additional approved GPS attachments with read-back and restart checks |
| `run.py route` | Original ZIPs, verified workout receipts and login | One locally approved GPS attachment for an existing SG workout, then independent read-back |
| `run.py recover` | Existing ledgers, original ZIPs and login | China and SG reads, private GPX export and separately approved SG point recovery |
| `run.py remainder` | Original ZIPs and local receipts | Offline shape and exclusion counters |
| `FINISH.cmd` or `run.py finish` | Original ZIPs, local receipts and login | Separate approval for workout, sleep and additional metrics scopes |
| `run.py batch` | data/input/ | Offline counts against a simulated target initialized from the SG ZIP |
| `run.py batch --simulate --resume` | data/input/ | Simulates additions with a separate private ledger, no network |
| `run.py compare` | data/input/ and login | Live GET-only SG comparison, no upload |
| `IMPORT.cmd` or `run.py import` | data/input/ and login | Live comparison followed by explicitly confirmed eligible sleep uploads |
| `METRICS.cmd` or `run.py metrics` | data/input/ and login | Live numeric samples and separately confirmed groups, up to 50 per request |
| `PLAN.cmd` or `run.py plan` | Two original encrypted ZIPs | Validates and compares the snapshots in memory, then simulates batches |
| `run.py plan --resume` | Same inputs | Keeps a plaintext SQLite checkpoint under `private/` |
| `PILOT.cmd` or `run.py pilot` | Original pair and owner sign-in | **Live** one-record pilot after typing `PILOT` and authorizing Xiaomi. Already completed. Skip it for development |

For the legacy plan and pilot commands only, place the original, unopened archives in [private/](private/README.md). Keep both original names. Enter their shared ZIP password in the terminal. No password belongs in source code, a command, or a prompt to Codex.

The historical pair produced 119,273 candidates and 121 simulated batches. Both exports predate the uploads. The original planner cannot report current SG state. Use `run.py metrics --review` for read-only SG reconciliation of pending point receipts and sample verification. Preserve all per-user state across project updates.

## Project map

| File | Responsibility |
|---|---|
| [run.py](run.py) | Entry modes, input discovery, isolated test runner, local audit and live-mode prompt |
| [app/migrate.py](app/migrate.py) | Archive ingestion, normalized identities, SQLite comparison and batch simulation |
| [app/check_global.py](app/check_global.py) | Source registry, marker selection and sleep interval rules |
| [app/global360.py](app/global360.py) | Global build check, DTO drafts, time offsets and track indices |
| [app/batch.py](app/batch.py) and [ledger](app/batch_ledger.py) | Offline reconciliation, fake destination, single-writer state |
| [app/sg_compare.py](app/sg_compare.py) and [import](app/sg_import.py) | SG preflight, live read-only comparison and bounded sleep upload |
| [app/sg_metrics.py](app/sg_metrics.py) | Numeric measurement checks, sample qualification, reservations and exact verification |
| [app/sg_workouts.py](app/sg_workouts.py) and [finish](app/sg_finish.py) | Workout summaries, remaining sleep and additional measurements |
| [app/recovery.py](app/recovery.py) and [routes](app/routes.py) | Reconciliation, local GPX export and offline viewer |
| [app/sg_route.py](app/sg_route.py) | Original GPS attachments and independent download checks |
| [app/cloud.py](app/cloud.py) | SG-only live pilot, read-before-write, receipt and read-back |
| [app/login_window.py](app/login_window.py) | Interactive login, worker lifecycle, cancellation and manual refresh |
| [app/runlog.py](app/runlog.py) | Allowlisted execution events and counters |
| [tests/](tests/) | Synthetic ZIPs, fake transport, UI and project tests |
| [app/vendor/](app/vendor/) | Bundled runtime subset and upstream license notices |

## Documentation

- [Research notes](docs/RESEARCH.md) describe the tested device, performance work and unanswered questions.
- [Original workflow](docs/WORKFLOW.md) explains the Windows prompts, local state and recovery steps.
- [Handoff and decisions](docs/HANDOFF.md) records the outcome, evidence boundaries and next work.
- [Data model and counts](docs/DATA.md) covers the export tables, source identities and offsets.
- [Cloud pilot and recovery](docs/PILOT.md) explains the original success, locks and error codes.
- [Batch implementation plan](docs/BATCH-PLAN.md) explains selection, replay protection and verification.
- [Development and packaging](docs/DEVELOPMENT.md) covers offline debugging and private files.
- [Evidence and dependencies](docs/EVIDENCE.md) lists the APK findings and reference sources.
