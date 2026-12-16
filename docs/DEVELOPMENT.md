# Development guide

## Workspace

Use the [version record](VERSIONS.md) to reproduce the tagged build. The offline `--version` command reports the project version before opening a run log or looking for archives. Keep the release string in [project_version.py](../app/project_version.py) separate from planner and ledger versions. Before tagging a new release, verify the clean package, update the version record and check that the Git tag matches the command output.

Open the folder containing run.py. VS Code tasks use the workspace root as their working directory. The launcher prefers the Windows Python launcher and falls back to python. Windows execution policy changes, administrator privileges and a separate environment are unnecessary for the bundled workflow.

The interpreter flags isolate Python from user site packages and disable bytecode files. The entry point explicitly adds app/ and app/vendor/ to the module search path. Tests use unittest, temporary directories and fake HTTP responses. The offline audit hook blocks common Python socket calls. It is a development guard, not a security sandbox for unknown code.

## Local commands

```powershell
py -3 -I -S -B -X utf8 run.py test
py -3 -I -S -B -X utf8 run.py plan
py -3 -I -S -B -X utf8 run.py plan --resume
```

Only the first command is needed for a clean checkout. Expect 144 tests. Planner version 5 rejects older plaintext checkpoints after stricter CSV, timestamp, registry and JSON checks. Preserve prior checkpoints separately.

The new commands read data/input/. Use the batch command for an offline preview. The compare, import, metrics and finish commands contact SG. Recovery and the route commands contact China and SG. Full recovery mode can create private, unencrypted GPS files under data/routes/. The program prompts locally for the ZIP password on each run and keeps it in memory only.

Use the last command only when you accept a local plaintext health database. The database fingerprints include both archive files and the planner version. Changing the input pair requires a new offline database. Preserve previous state privately. Do not change or remove any live receipt.

| Test file | Coverage |
|---|---|
| test_sg_route.py | Fake signed file lookups, independent storage, object identity, pilot and batch reservations, interrupted upload, restart, wrong owner, and byte comparison |
| test_recovery.py | Scoped recovery, durable secondary receipts, cancellation, read disagreements, FDS host checks, native decryption and offline GPX |
| test_batch.py | Offline selection, partial success, replay prevention, privacy and process locking |
| test_remainder.py | Offline summary checks, source overlaps, fixed metadata counters and receipt exclusion |
| test_finish.py | Encrypted synthetic sport reads and uploads, mismatches, interruptions, resume, additional raw shapes |
| test_sg_metrics.py | Per-type examples, encrypted fake batches, wrong offsets, partial results, restart and limits |
| test_sg_import.py | Encrypted fake SG reads, prior pilot, approvals, crashes and verified restart |
| test_migrate.py | Synthetic export ingestion, conflicts, malformed rows, resumable simulation, draft checks |
| test_cloud.py | Fake SG responses, wrong owners, redirects, conflicts, failures and exact read-back |
| test_login.py | Worker lifecycle, stale replies, QR cancellation and a mocked Tk interface |
| test_project.py | Offline version reporting, private log filtering, input discovery, offline guard, cancellation, double-run and ambiguous acknowledgement |

A test simulating a POST produces no external request. No automated test requires an account. Exit codes for the runner are 0 for success, 1 for failed tests, 2 for a stop or cancellation, and 3 for an unresolved live outcome. The console remains open after a CMD launcher completes.

## Privacy and distribution

- Review every staged file before publishing a commit. Git ignore rules and VS Code exclusions do not prevent third-party software from reading files. Avoid a synced workspace.
- Never place exports, APKs, route downloads, log files, SQLite databases or secrets in a release. Do not compress the whole live workspace. Use the provided source packager from a clean checkout.
- The source packager works on the files in the checkout, including any untracked files matching its allowlist. The ZIP contains no Git history and configures no remote.
- The launchers use the bundled runtime modules. Refresh dependencies only after reviewing compatibility and preserving notices. The source archive contains no package installation task.
- To create a distribution from reviewed sources, run `py -3 -I -S -B tools/package.py`. It selects known source folders, excludes runtime state and verifies ZIP integrity. Always review project files for embedded secrets too. Extract to an empty path, then run the offline suite.

## Known limitations

Read the [research notes](RESEARCH.md) for hardware compatibility, verification boundaries and performance experiments.

The original combined project was tested with Python 3.12 on Linux. The revised suite passed on Windows with Python 3.14. The new Windows sleep workflow completed in an interactive console. The owner ran the preceding 0.6.1 build on Windows. The new CMD wrappers, installed Windows interpreter, actual phone UI and Xiaomi services were not exercised together in this packaging run. Tk is required for the graphical QR window. The fallback terminal can display the QR itself. Keep screenshots private.
