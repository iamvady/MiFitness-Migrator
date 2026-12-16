# Original Windows workflow

This reference documents one completed Smart Band 9 Pro migration. Start with the [offline checks](../README.md#start-offline) and [compatibility notes](RESEARCH.md). The live commands depend on the original account, device pair and migration state. Keep every receipt. There is no verified rollback.

Use the English confirmation phrase printed by the running program. A number in a prompt applies only to the displayed scope. Press Enter at a confirmation prompt to cancel. The historical one-record launcher is now named `PILOT.cmd`. The pilot already succeeded and must be skipped.

## Sleep and measurements

Create **data/input/** under the project root and place the original c3 and sgp2 ZIPs there with their original names. Git ignores the whole data directory. Keep it on a private local drive. Double-click **IMPORT.cmd** for the interactive migration. It asks for the shared ZIP password locally. The password is used in memory for this run only. Never share passwords or login artifacts.

The app checks the export pair, asks for a local Xiaomi login, compares the SG markers and old pilot, then scans the historical sleep windows. Review the displayed count, exclusions and date range. Only the exact local confirmation **IMPORT followed by a space and the count** enables real writes. There is no verified rollback. Check several dates in Mi Fitness after synchronization. If a write is uncertain, keep the state files and use the comparison command. Do not rerun the old pilot.

After the sleep run, **METRICS.cmd** handles supported numeric measurements. Enter the ZIP password again locally. Only the original pair has a confirmed UTC+7 rule for missing offsets. Review the proposed single-record examples and confirm **SAMPLE followed by the count** for real writes. Every example must match an independent read. Check the dates displayed in the app before confirming the separate bulk prompt. The ceiling includes records that may be skipped after reading SG. Keep all receipts after an interruption.

## Remaining history

For this pair, run `py -3 -I -S -B -X utf8 run.py remainder` for a counts-only local inspection of the candidates left over from the original sleep and metrics runs. It requires those two local ledgers. Use `run.py finish --review` to compare workout and sleep summaries and review supplemental point receipts on SG without submitting records.

**FINISH.cmd** processes workout summaries first, then eligible sleep and additional numeric families. Every live submission requires local approval. Use `run.py finish --part sport`, `--part sleep` or `--part extra` for an independent phase. For workouts, the sample prompt uses `WORKOUT SAMPLE 1` and the bulk prompt uses `WORKOUT` followed by the count. This command never downloads GPS files. A summary cannot guarantee a route map or per-second detail. Check the first workout in Mi Fitness before confirming the remaining scope.

### Recovery for the original export pair

Run `py -3 -I -S -B -X utf8 run.py recover --review` for cloud reads only. It uses the existing local ledgers, original exports, local ZIP prompt and interactive login. It checks the outstanding sleep sessions and point receipts, and looks for keyed GPS attachments on verified China workout summaries.

The separate `run.py recover` command also exports validated GPS tracks to a new private folder under `data/routes/`. Open its `index.html` offline for a route diagram. GPX files contain precise times and locations in plaintext. Keep the entire folder private. The GPS reader uses the bundled mifit FDS modules listed in [Evidence](EVIDENCE.md#gps-file-reader). It cannot attach files to existing SG workouts.

Only this recovery command can propose a new manual point scope from the historical 100-record transaction. Read the displayed warning before typing `RECOVER` followed by the count. Enter cancels. One approval covers the listed points in groups of up to 25. Every group requires fresh checks. No sleep session or workout is submitted in this mode.

### Historical GPS results and pilot

**All 7 recovered GPS files have verified SG read-backs.** The owner confirmed the first map in Global before approving the other six. All seven decrypted files matched the original binaries and the existing workout summaries remained unchanged. The [GPS results](GPS-RESEARCH.md#subsequent-six-files) are separate from the candidate counts. Phone display of the last six maps has not been independently checked.

The separate `py -3 -I -S -B -X utf8 run.py route --review` command uses the original pair and verified workout receipts. It contacts Xiaomi for comparison only. The command without `--review` can request a single SG upload after showing the local workout date and receiving `GPS 1`. It transfers precise location history from China. Confirm only if GPS cloud sharing is intended. There is no verified rollback. Preserve `MiFitnessBatch/sg-gps.sqlite`. A later run checks the original reservation and cannot select a second workout. See [GPS evidence](GPS-RESEARCH.md).

### Remaining historical GPS attachments

The owner confirmed that the first transferred route appeared inside the original workout on Global. The separate command `py -3 -I -S -B -X utf8 run.py routes --review` checks the pilot and all subsequent receipts before comparing unattempted files. Omit `--review` to request local approval for up to six missing attachments. Review the displayed workout dates before confirming `GPS` followed by a space and the proposed count. The original workout summaries and My Routes library are left unchanged.

Each original file gets a separate durable reservation in the attachments table of the same GPS ledger. Preserve this database. A new run reads earlier attempts before asking for approval of any remaining files. Keep the original pair and the verified workout ledger on this computer.
