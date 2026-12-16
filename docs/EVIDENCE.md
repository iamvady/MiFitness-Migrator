# Evidence register

See the [pinned version record](VERSIONS.md) for reproduction and the [research checklist](RESEARCH.md#when-a-migration-stops) for investigating newer builds.

## Local evidence

The owner supplied a Global Android bundle, two encrypted data exports and the result of one live upload. This handoff includes no APK or health files. The inspected build was Mi Fitness Global 3.60.0i, version code 360000. The archive held a base APK and 33 splits. Static analysis does not authenticate the publisher signature or identify the actual version on a separate phone.

| Original file | SHA-256 |
|---|---|
| Global APKM | `0cb80109487762657fe6251b0e1d1b60bee7b46b2aafe34c6d1acb247ffdd363` |
| base.apk | `9c9ef140540a2d0a61d1972eadeafa7fece1a8cf3f810d4da090658b33f9de05` |
| classes9.dex | `c9c1f3d960b9dc5aa7713c09e37d893f2a685b8fae53a5d388ec1708cc5cf9d0` |
| Previous MiFitness-Cloud-v0.6.1.zip | `513293e6523639146aa506e023878f1e451cdfcacc1340f3d0c1c52def42c823` |

### Build-specific observations

| Class or resource | Observation |
|---|---|
| AppComponent.initFlavor, 0x32926c | Marks the build as Play |
| HealthKitGraySwitchComponent, 0x2925a0 | Play startup branch stores sync line 1 |
| CloudSyncLineRouter, 0x28251c | Reads a stored sync line. In this sample line 1 leads to FitnessDataRequest |
| IncrementalSyncController, 0x289c68 and 0x289d08 | Uses SID, key, timestamp, optional zone context, string value and workout category |
| FitnessDataRequest, 0x28f498, 0x28f740 and 0x28f1b8 | Uses a phone identifier separate from source SID and serializes a data envelope |
| assets/region.json | Vietnam maps to sg in this bundle |
| SportBasicReport and sleep report models | Field timezone uses quarter-hour units in these models |

The [extracted field reference](../reference/global-contract.json) describes model names and annotations from this APK. Model nullability alone cannot establish remote requirements. The live pilot used the raw fitness path only. Later SG reads confirmed the uploaded workout summaries. Aggregate writes remain unverified. The official app's actual network traffic was not captured.

## External references

- [Jenwein/mifit](https://github.com/Jenwein/mifit) and [mifit 0.4.0](https://pypi.org/project/mifit/0.4.0/) document the unofficial reader, QR lifecycle, regional routing and SDK limitations. The custom live pilot is separate from that reader.
- [Aaron-gx cloud bindings](https://github.com/Aaron-gx/mihealth-api/blob/main/cloud_api.py) and [research notes](https://github.com/Aaron-gx/mihealth-api/blob/main/REVERSE_ENGINEERING.md) provide comparative Android model evidence. Their source build differs from the Global sample.
- [Mi-Fitness-Sync](https://github.com/kevinkwee/Mi-Fitness-Sync) is a reference for reading workout data and exporting to other services. A transfer to another platform does not demonstrate imports into Global.
- [Xiaomi account portal](https://account.xiaomi.com/) provides the official account UI. Never copy a personal challenge URL into documentation.

The project vendors selected modules from mifit 0.4.0 with empty package initializers, along with qrcode, requests and their required pure-Python runtime components. The upstream wheel hashes are recorded in [wheels.sha256](../app/vendor/wheels.sha256). They refer to the original wheels, not the reduced bundled trees. Retain the mifit LICENSE and THIRD_PARTY_NOTICES under app/vendor/licenses/ and each dependency's license files. The upstream references are evidence for the historical implementation, not live assurances of compatibility.

## Workout comparison reference

The [mifit 0.4.0 source distribution](https://pypi.org/project/mifit/0.4.0/) contains a workout summary reader in mifit/domains/workouts.py. Its GET uses Unix seconds and a paged sport_records list. The local Global contract provides the separate upload route and DTO annotations. Neither establishes successful uploads for this account. Only exact SG read-back and owner UI checks provide runtime evidence.

The activity reader in [mifit 0.4.0](https://pypi.org/project/mifit/0.4.0/) relates activity duration to the count of raw intensity rows. The supplementary validator therefore also accepts an intensity object containing only a matching integer time. It preserves the exact event without synthesizing a duration, level or aggregate. A separate sample read-back remains mandatory.

## GPS file reader

The bundled subset now includes unmodified `mifit/fds/ids.py`, `binary.py` and `layouts.py` from the pinned [mifit 0.4.0 wheel](https://pypi.org/project/mifit/0.4.0/), with an empty local package initializer. The wheel digest and original license notices are preserved. The local reader implements a restricted signed download lookup and uses Windows CNG to decrypt in memory. The supported GPS layouts are version 2 for protocol types 22 and 23. Synthetic fixtures cover byte order, header binding, segment breaks, invalid positions, projection and GPX serialization.

[Xiaomi's route navigation instructions](https://www.mi.com/global/support/faq/details/KA-741723/) describe opening GPX or KML files for navigation on supported devices. They provide no procedure for linking a file to an existing historical workout. The separate attachment workflow uploaded seven original GPS files while preserving the existing workout summaries. The GPX viewer and export path operate locally.

See [Historical workout GPS on Global](GPS-RESEARCH.md) for the separately examined upload and retrieval paths, offline codec checks and remaining uncertainties.
