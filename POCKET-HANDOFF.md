# Bimmhacks Pocket · iOS developer handoff

**Pocket 0.2.1, build 4** runs on iPhone and iPad with iOS or iPadOS 16 or later.
It opens on Home. Vehicle, Reports and Backups are separate tabs. The native app uses the
MHD Red ENET adapter's Wi-Fi for live diagnostics. It needs no Pocket box for offline work.

## Request for the original developer

Please continue in the [Bimmhacks repository](https://github.com/waliworld/Bimmhacks).
Keep the native app, desktop installer and Pocket box page working independently.
Start by verifying a signed build on a physical iPhone with the red MHD ENET adapter.
Record the phone model, OS version, adapter model and test results without customer data.
Keep the existing read-only workflow available throughout any further work.

The owner asked about desktop feature parity, including Store installation and SSH access.
Build 4 has no Store installer, SSH client, SSH rooting, vehicle coding capture or restore,
remote technician portal or one-click installer. These features do not appear after connecting.
Keep privileged operations out of the diagnostic flow. Document any officially supported
access requirements separately. Do not collect private keys, credentials or unredacted reports.

## Source and downloads

| Item | Where to get it |
| --- | --- |
| Entire repository at the app build | [Source tree at 9e83221](https://github.com/waliworld/Bimmhacks/tree/9e83221901430c91267cdbc78a97b0151013537d) |
| Native project | [ios/](https://github.com/waliworld/Bimmhacks/tree/9e83221901430c91267cdbc78a97b0151013537d/ios) · [Xcode ZIP](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Pocket-iOS-0.2.1-Xcode.zip) |
| Physical-device package | [Unsigned arm64 IPA](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Bimmhacks-Pocket-0.2.1-unsigned.ipa) |
| IPA, install instructions and fictional reports | [Offline test kit](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Pocket-0.2.1-Test-Kit.zip) |
| Integrity checks | [SHA256SUMS](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/SHA256SUMS) · [Original Mac build and tests](https://github.com/waliworld/Bimmhacks/actions/runs/52248548843) |

The unsigned IPA has SHA-256
`90b07b90f1baa5ddc0fe1aaa129f8920eb2d1df169d6f329639c386885cd8214`.
Check it before signing. Use your own Apple development identity locally. Signing changes
the file hash. Opening the IPA in Files or Safari alone cannot install it.

## Where the behavior lives

| Path in the repository | Responsibility |
| --- | --- |
| `ios/Pocket.xcodeproj` | Shared Pocket scheme, arm64 app and navigation UI test target |
| `ios/Pocket/PocketApp.swift` | Four tabs, sample comparison, document picker and export confirmation |
| `ios/Pocket/PocketModel.swift` | Live read lifecycle, Wi-Fi changes, file cancellation and independent report and backup selections |
| `ios/Pocket/Adapter.swift` and `ios/Core/WiFiLink.swift` | Local Wi-Fi and gateway checks, two read-only vehicle requests |
| `ios/Core/HeadUnit.swift` | VIN and fault reply validation, including partial coverage |
| `ios/Core/Report.swift`, `ReportImport.swift` and `ReviewFiles.swift` | File parsing, VIN matching, comparison, desktop timestamps and NCD checks |
| `installer/obd_reports.py` | Desktop interoperability for exported reports |
| `docs/POCKET.md` | Separate box-hosted browser product. A box PIN screen identifies this version. |
| `.github/workflows/pocket-ios.yml` and `ios/build-ipa.sh` | macOS CI, unsigned device build, iPhone navigation and iPad launch |

## Acceptance checks

1. With Wi-Fi off, open **Home → Try a sample comparison**. Switch to Partial. The count
   must become unknown and the differences must disappear. Close the sample without changing
   any loaded files.
2. In **Reports**, open the kit's reference JSON, then the comparison TXT. Expect `DDEEFF`
   only in the second scan, `AABBCC` only in the reference and `112233` in both. Try the
   partial scan and different-VIN fixtures. Neither should show old results.
3. In **Backups**, choose an extracted Bimmhacks JSON manifest. Check the CAFD IDs and
   select the listed NCD files together. Checksum verification requires recorded SHA-256
   values. A names-only result cannot establish file integrity. Neither result proves a
   backup is restorable. Returning to Reports should preserve the previous comparison.
4. For the pending physical test, park safely, close other diagnostic apps and join the red
   adapter's Wi-Fi in Settings. In **Vehicle**, confirm the adapter's documented gateway.
   Allow Local Network access and tap **Read VIN and faults**. Verify the displayed VIN suffix.
   Test an interrupted read and confirm the warning persists. Wi-Fi alone does not prove
   the vehicle is reachable.
5. Save a report to local Files and open it in desktop OBD Reports. Check the VIN and fault
   list locally. Exports include the full VIN. Use synthetic files for issues and commits.

## Reproduce the build

From the repository root with Swift and Python 3 installed, run the offline checks.

```sh
swift test --package-path ios
python3 ios/Checks/model_checks.py
```

On a Mac with Xcode 16 or later, open `ios/Pocket.xcodeproj`, select the Pocket scheme and
run the tests on an iPhone simulator. To build an unsigned device package, run
`bash ios/build-ipa.sh`. The output is `ios/build/Pocket-unsigned.ipa`. The original bundle ID
is `com.waliworld.BimmhacksPocket`. For a physical development install, select your own team
in Xcode or sign the downloaded IPA locally.

Build 4 passed 34 core tests, 30 simulated model checks, an iPhone navigation test and an iPad
simulator launch. Physical MHD Red ENET operation remains unverified. For a new build, increment
the build number, repeat the checks and preserve the existing versioned downloads and hashes.
