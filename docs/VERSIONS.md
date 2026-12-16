# Version record for v0.7.0

[Mi Fitness Migrator v0.7.0](https://github.com/iamvady/MiFitness-Migrator/tree/v0.7.0) is the first tagged snapshot of the batch and GPS workflows. Use this tag when comparing results with the original project. The live observations in the [handoff](HANDOFF.md) came from successive development builds. Release verification used synthetic fixtures. No cloud operation was repeated to produce this tag.

## Reproduce the offline checks

From a directory outside the working migration folder, create a fresh checkout. Keep any existing receipts and local databases in place.

```powershell
git clone --branch v0.7.0 --single-branch https://github.com/iamvady/MiFitness-Migrator.git MiFitness-Migrator-v0.7.0
Set-Location MiFitness-Migrator-v0.7.0
git rev-parse HEAD
py -3 -I -S -B -X utf8 run.py --version
py -3 -I -S -B -X utf8 run.py test
```

Record the full commit ID when reporting differences. Expect `Mi Fitness Migrator 0.7.0` and **144 tests** with `OK`. The Python launcher selects a local Python 3 interpreter. Check `py -3 -V` separately if comparing patch versions. Tests require no band, account, exports, APK or firmware file.

## Compatibility record

| Component | Version or observation | What the pin means |
|---|---|---|
| Migrator | `v0.7.0` | Tagged source, English UI, batch ledgers, recovery, GPS attachments and offline tests |
| Historical pilot | `0.6.1` | Earlier one-session Windows build. Its original archive hash is in the [evidence register](EVIDENCE.md#local-evidence) |
| Python | `3.14.11` on Windows | Interpreter used to test this release. See [development notes](DEVELOPMENT.md) for earlier environments |
| Snapshot planner / batch policy | `5` / `1` | Internal versions used for checkpoint and simulation compatibility. Keep existing state intact |
| Device | Xiaomi Smart Band 9 Pro | One device with active `miwear.watch.n67cn` and `miwear.watch.n67gl` entries, same account and source identity |
| Band firmware | China configuration followed by Global firmware | Exact builds and firmware image hashes were not recorded. No firmware image was analyzed for this release |
| Android app, static reference | Mi Fitness Global Play `3.60.0i`, version code `360000` | Examined APKM with one base APK and 33 splits. [SHA-256 values](EVIDENCE.md#local-evidence) identify the sample |
| Android app, phone checks | Exact installed build unknown | The owner confirmed the first sleep session and first workout map. The reference APK cannot identify the app installed on that phone |
| GPS reader | Layout version `2`, protocol types `22` and `23` | Scope of the bundled reader. See [GPS evidence](GPS-RESEARCH.md) |
| Cloud | China `c3` to Singapore `sgp2` | Observed direction only. Server behavior can change independently of client versions |
| Missing offsets | UTC+7 for the original export pair | Owner-confirmed local rule. New exports require separate evidence |

## Bundled dependencies

The tag pins the actual files in [app/vendor](../app/vendor/). The [wheel manifest](../app/vendor/wheels.sha256) records SHA-256 hashes of the original distributions. The bundled subset has its own Git history. A wheel hash cannot verify an individual extracted module. The default isolated launcher uses the bundled files without a pip installation.

| Distribution | Version |
|---|---|
| certifi | `2026.11.20` |
| charset-normalizer | `3.5.3` |
| idna | `3.22` |
| mifit | `0.4.0` |
| qrcode | `8.2` |
| requests | `2.34.2` |
| urllib3 | `2.8.1` |

## Comparing a future build

Keep this tag unchanged. Test a separate checkout of the candidate revision against the same synthetic cases. Record the first diverging stage and the relevant versions. If a difference persists, follow the [research checklist](RESEARCH.md#when-a-migration-stops). A tag reproduces the source code. It cannot freeze Xiaomi's services or establish support for another model.
