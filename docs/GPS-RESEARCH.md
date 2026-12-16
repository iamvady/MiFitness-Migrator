# Historical workout GPS on Global

## Conclusion

All seven available historical China GPS files were attached to seven existing Singapore workouts. Independent downloads matched the original files and the summaries stayed unchanged. The owner confirmed the first map on the phone. The six subsequent maps have cloud verification only.

## Evidence on the owner's account

The earlier recovery matched 21 China summaries against the original export and previously verified SG summary receipts. Seven China lookups supplied a file key. All seven files decrypted and passed the GPS reader. No corresponding SG lookup supplied a key. This is consistent with the owner's report that Global could not get route information. It does not establish the cause of every such message.

### Live pilot on 16 December 2026

After an initial read timeout before reservation, the second run verified the account, SG markers and prior sleep control. Both regional summaries matched the original. SG returned a file entry without a decryption key and the signed storage GET returned HTTP 404. After local approval, the client rechecked absence, reserved one slot, requested one upload link, and sent one encrypted file. A fresh SG lookup and download yielded a valid GPS binary with the original SHA-256 after decryption. The summary still matched exactly. A read-only SQLite quick check passed. The single verified attachment receipt matched the original verified workout identity, pair and content digest. The owner confirmed the map in the Global app before separately authorizing the remaining six attachments.

The local GPX exports contain time and position only. The viewer uses projected coordinates. Neither is a lossless substitute for the original binary. Use the original China file, including its header, validity flags and extra point fields, for any transfer. Never fabricate coordinates or replace a workout.

### Subsequent six files

The authorized routes run first downloaded and verified the pilot attachment again. Among 20 other verified workouts, six had retrievable China GPS files and confirmed missing SG attachments. After one local approval, the client reserved and sent each file once. All six matched fresh SG reads, including the original SHA-256 of the decrypted content, GPS structure and unchanged summary. The run finished with zero conflicts and no pending writes. The GPS database passed a read-only SQLite quick check. Seven distinct workout receipts and seven distinct file digests matched seven verified workout summaries. The workout ledger still contains 21 verified summaries. No entries were added to My Routes.

The other 14 summaries had no retrievable China GPS attachment in this scan. This result does not determine whether GPS was recorded originally.

## Static observations

The APKM and base matched the [pinned hashes](EVIDENCE.md). The inspected build was Global 3.60.0i Play. The locations below refer to DEX code-item offsets in that build. The method numbers are local to each DEX. No APK, raw responses or private identifiers are part of this report.

| DEX | Method or interface | Finding |
|---|---|---|
| 9 | IncrementalSyncController.syncSportWithServer, 0x289918 | Calls the sport report push and then a separate sport file push. |
| 9 | FitnessFDSDataDaoUtils.uploadNoLocalPhoneDataToFDS, 0x26d134 | Identifies GPS as sport file type 2, checks GPS upload preferences, reads stored bytes, and passes them with the source and data ID to the file uploader. |
| 9 | FitnessPersistUtils.notUploadGps2Server, 0x2a4c14 | Checks the app's upload preference and country restriction. The observed region check at 0x2a4b64 pairs SG with KR. It does not single out Vietnam. Respect the owner's GPS sharing setting. |
| 9 | FitnessFDSUploader.genDataIdKeyBytes and genFdsUrlItem, 0x22c288 and 0x22c550 | For second-based reports the same six-byte key and source hash are used by upload and download. The reference uses report time, quarter-hour offset, sport protocol and file type. |
| 9 | CloudSyncLineRouter.genFDSUploadUrl, 0x27ed9c | The Fitness and HealthKit paths are separate. The previously examined Play sync line uses FitnessFDSRequest. |
| 9 | FDSApiService methods 11242 and 11243, FitnessFDSRequest.getFDSUrl, 0x28fb8c | The download and upload lookups share the same request object and annotation types, with separate paths under healthapp. The response is a map keyed by the specific file reference. |
| 9 | FitnessFDSUploader.uploadToFDS, 0x22c744, upload, 0x22c32c, uploadRequest, 0x22ca08 | The client selects the matching map entry, encrypts the original bytes using the returned object key and serializes the encoded string as JSON. It uses the returned URL and method. A successful HTTP response alone provides insufficient evidence of persistence. |
| 9 | AESCoder, 0x2a4acc, 0x2a4a38, 0x2a4a64 | The file codec uses AES-CBC with standard block padding, the same IV as the reader and unwrapped unpadded URL-safe Base64. |
| 9 | SportSyncFinishController.reportSportSyncInfo, 0x28b450 and FitnessDataRequest.reportSportSyncInfo, 0x28ecd8 | A separate statistics call reports status. Whether the backend uses it for visibility is unknown. Do not synthesize a successful sync report. |
| 8 | FitnessDataId.Builder.sportType, 0x393c4c and FitnessDataId.genDataTypeByte, 0x393eec | The sport flag occupies bit 7, the protocol is shifted by two, and the GPS file type is 2. The report fields are time, timezone and proto_type. The start_time field is separate. |
| 8 | FitnessFDSDataGetter.getSportGpsData, 0x41bee8, and getFDSStoreData, 0x41bd18 | Checks the report version and origin, constructs a type 2 file reference from the report, checks local storage and can fetch the file from the cloud. It parses the returned binary as workout data. |

The SHA-256 of classes8.dex was `7c66cbf9b9cfdc5deea49b020f71826d93977669551c4abecf9ec85e693000a9`. The [Xiaomi FDS client](https://github.com/XiaoMi/galaxy-fds-sdk-python/blob/master/fds/galaxy_fds_client.py) documents general object storage operations. It does not establish Mi Fitness permissions or historical backfill support.

## Offline validation

The Windows CNG codec was checked against an independently generated test vector. A synthetic file was encrypted with one key, decrypted, parsed, encrypted with a different key and decrypted again in memory. An independent test reconstructed the file reference from the observed Play code and checked it against the bundled reader while varying the report time, protocol and source. The recovered bytes matched the original, including non-coordinate fields. Tests also cover block boundaries and invalid keys. These checks contact no account.

## Requirements for a conclusive live result

Use a separately approved scope of one missing attachment. Revalidate both regions and the exact original summary, confirm the target file is absent and keep the original source ID. Reserve the attempt before requesting a write capability. Verify the returned destination independently. Read the file back using a fresh SG lookup, decrypt it, compare every byte to the source, and verify that the summary is unchanged. Stop on any ambiguous outcome and keep the receipt. App visibility requires a separate check on the owner's phone.

## Single-attachment workflow

The route command in `app/sg_route.py` is independent of the legacy sleep pilot and the summary importer. It scans verified summaries from newest to oldest. Both regions must return an exact match. The SG download lookup must identify the requested file, supply no key and return a signed download whose storage response is HTTP 404. The program checks these conditions again after approval. Unknown results, redirects and permission errors cannot establish absence. The read-only review option never requests an upload link.

The trial ledger has one slot across runs. Before requesting an upload link the program commits the pair digest, workout identity and summary digests, source file digest and approval digest. No location, ticket, password or account credential is stored there. The upload client requires the same storage destination and a signed PUT, uses an isolated session with TLS verification and sends a conditional create request. The client never retries a write. No synchronization statistics or sport summaries are submitted. Conditional header support on the service is unverified.

After transmission, only GET requests are used. Verification requires a fresh SG lookup, successful download, valid GPS structure, matching SHA-256 of decrypted bytes and an unchanged SG summary. An existing receipt always leads to read-only reconciliation, including on restart after a lost response. Synthetic tests simulate a timeout before and after storage, changed data, destination mismatch and a crash after reservation.

The first live preflight ended in a signed GET timeout before any reservation or upload request. The pilot now allows up to two freshly signed reads after a transient first-page failure with no response. It waits three and eight seconds and caps reconnections at five per reader. This applies only to summary, marker, daily and download-link reads. Cursor reads, TLS failures, upload links and file writes are excluded.
