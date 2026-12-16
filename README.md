# Mi Fitness Migrator

**Developer handoff · 16 December 2026 · Windows and VS Code**

Restore a person's own Mi Fitness history from a Mainland China export (`c3`) into their existing Global account in Vietnam (`sgp2`). The goal is to see the original records in Mi Fitness after synchronization. The project is independent of Xiaomi.

**119,250 of 119,273 original candidates have exact SG read-backs (99.981%).** These include all 21 workout summaries, 95 sleep records including the pilot, and all 119,134 other raw measurements. The owner confirmed the pilot in the Global app. Cloud verification does not establish app visibility or daily totals. Keep all receipts. The [handoff](docs/HANDOFF.md#recovery-verification) covers the 23 held sleep sessions and seven GPS routes recovered locally.

## Owner workflow on Windows

Create **data/input/** under the project root and place the original c3 and sgp2 ZIPs there with their original names. Git ignores the whole data directory. Keep it on a private local drive. Double-click **IMPORT.cmd** for the interactive migration. It asks for the shared ZIP password locally. The password is used in memory for this run only. Never share passwords or login artifacts.

The app checks the export pair, asks for a local Xiaomi login, compares the SG markers and old pilot, then scans the historical sleep windows. Review the displayed count, exclusions and date range. Only the exact local confirmation **NHAP followed by a space and the count** enables real writes. There is no verified rollback. Check several dates in Mi Fitness after synchronization. If a write is uncertain, keep the state files and use the comparison command. Do not rerun the old pilot.

After the sleep run, **METRICS.cmd** handles supported numeric measurements. Enter the ZIP password again locally. Only the original pair has a confirmed UTC+7 rule. Review the proposed single-record examples and confirm **MAU followed by the count** for real writes. Every example must match an independent read. Check the dates displayed in the app before confirming the separate bulk prompt. The ceiling includes records that may be skipped after reading SG. Keep all receipts after an interruption.

## Remaining history

For this pair, run `py -3 -I -S -B -X utf8 run.py remainder` for a counts-only local inspection of the candidates left over from the original sleep and metrics runs. It requires those two local ledgers. Use `run.py finish --review` to compare workout and sleep summaries and review supplemental point receipts on SG without submitting records.

**FINISH.cmd** processes workout summaries first, then eligible sleep and additional numeric families. Every live submission is gated by local scope confirmation. Use `run.py finish --part sport`, `--part sleep` or `--part extra` for an independent phase. It never downloads GPS files. A summary cannot guarantee a route map or per-second detail. Check the first workout in Mi Fitness before confirming the remaining scope.

### Recovery for the original export pair

Run `py -3 -I -S -B -X utf8 run.py recover --review` for cloud reads only. It uses the existing local ledgers, original exports, local ZIP prompt and interactive login. It checks the outstanding sleep sessions and point receipts, and looks for keyed GPS attachments on verified China workout summaries.

The separate `run.py recover` command also exports validated GPS tracks to a new private folder under `data/routes/`. Open its `index.html` offline for a route diagram. GPX files contain precise times and locations in plaintext. Keep the entire folder private. The GPS reader uses the bundled mifit FDS modules listed in [Evidence](docs/EVIDENCE.md#gps-file-reader). It cannot attach files to existing SG workouts.

Only this recovery command can propose a new manual point scope from the historical 100-record transaction. Read the displayed warning before typing `GUI MOI` followed by the count. Enter cancels. One approval covers the listed points in groups of up to 25. Every group requires fresh checks. No sleep session or workout is submitted in this mode.

### Historical GPS results and pilot

**All 7 recovered GPS files have verified SG read-backs.** The owner confirmed the first map in Global before approving the other six. All seven decrypted files matched the original binaries and the existing workout summaries remained unchanged. The [GPS results](docs/GPS-RESEARCH.md#subsequent-six-files) are separate from the candidate counts. Phone display of the last six maps has not been independently checked.

The separate `py -3 -I -S -B -X utf8 run.py route --review` command uses the original pair and verified workout receipts. It contacts Xiaomi for comparison only. The command without `--review` can request a single SG upload after showing the local workout date and receiving `GPS 1`. It transfers precise location history from China. Confirm only if GPS cloud sharing is intended. There is no verified rollback. Preserve `MiFitnessBatch/sg-gps.sqlite`. A later run checks the original reservation and cannot select a second workout. See [GPS evidence](docs/GPS-RESEARCH.md).

### Remaining historical GPS attachments

The owner confirmed that the first transferred route appeared inside the original workout on Global. The separate command `py -3 -I -S -B -X utf8 run.py routes --review` checks the pilot and all subsequent receipts before comparing unattempted files. Omit `--review` to request local approval for up to six missing attachments. Review the displayed workout dates before confirming `GPS` followed by a space and the proposed count. The original workout summaries and My Routes library are left unchanged.

Each original file gets a separate durable reservation in the attachments table of the same GPS ledger. Preserve this database. A new run reads earlier attempts before asking for approval of any remaining files. Keep the original pair and the verified workout ledger on this computer.

## Open and check the project

1. Extract the entire folder to a private local drive outside OneDrive. In VS Code choose **File → Open Folder** and select the directory containing `run.py` and `AGENTS.md`.
2. Use Python 3.12 or newer with Tk on Windows. The launchers check for Python 3.10 or newer. The latest Windows test run used Python 3.14. The project ships its runtime modules, so no pip install is needed.
3. Double-click **TEST.cmd**. Alternatively, run the following from the VS Code terminal. Expect **143 tests** and `OK`. This needs neither a device nor any personal files.

```powershell
py -3 -I -S -B -X utf8 run.py test
```

In VS Code, **Terminal → Run Task** offers the offline tests and planner. There is no live task or automatic startup job. If Windows has only `python` on PATH, use the CMD launchers or replace `py -3` with `python`. On Linux or macOS use `python3`.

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
| `GHI-CLOUD.cmd` or `run.py pilot` | Original pair and owner sign-in | **Live** one-record pilot after typing `PILOT` and authorizing Xiaomi. Already completed. Skip it for development |

For the legacy plan and pilot commands only, place the original, unopened archives in [private/](private/README.md) only when planning locally. Keep both original names. Enter their shared ZIP password in the terminal. No password belongs in source code, a command, or a prompt to Codex.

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
| [app/cloud.py](app/cloud.py) | SG-only live pilot, read-before-write, receipt and read-back |
| [app/login_window.py](app/login_window.py) | Interactive login, worker lifecycle, cancellation and manual refresh |
| [app/runlog.py](app/runlog.py) | Allowlisted execution events and counters |
| [tests/](tests/) | Synthetic ZIPs, fake transport, UI and project tests |
| [app/vendor/](app/vendor/) | Bundled runtime subset and upstream license notices |

## Documentation

- [Handoff and decisions](docs/HANDOFF.md) records the outcome, evidence boundaries and next work.
- [Data model and counts](docs/DATA.md) covers the export tables, source identities and offsets.
- [Cloud pilot and recovery](docs/PILOT.md) explains the original success, locks and error codes.
- [Batch implementation plan](docs/BATCH-PLAN.md) defines the next milestones and tests.
- [Development and packaging](docs/DEVELOPMENT.md) covers offline debugging and private files.
- [Evidence and dependencies](docs/EVIDENCE.md) lists the APK findings and reference sources.

All project documentation is in English. The Windows prompts stay in Vietnamese for the owner. The source package excludes personal archives, the APK, live logs, secrets, recordings and local checkpoints.
