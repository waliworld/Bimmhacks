# Pocket for iPhone and iPad · 0.2.1 (4)

[Download the unsigned IPA](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Bimmhacks-Pocket-0.2.1-unsigned.ipa) ·
[Get the IPA with offline examples](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Pocket-0.2.1-Test-Kit.zip) ·
[Download the Xcode project](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Pocket-iOS-0.2.1-Xcode.zip)

Sign the IPA with your Apple development identity before installing on iOS or iPadOS 16+.
Open **Home → Try a sample comparison** without Wi-Fi. **Reports** and **Backups** also work
offline. **Vehicle** reads the MGU VIN and faults on a compatible local Wi-Fi gateway.
The app reviews existing backups and cannot write coding or install software on a vehicle.

The [developer handoff](../../../POCKET-HANDOFF.md) includes the test checklist, limitations
and source map. The [build log](https://github.com/waliworld/Bimmhacks/actions/runs/52248548843)
records the device build from [9e83221](https://github.com/waliworld/Bimmhacks/tree/9e83221901430c91267cdbc78a97b0151013537d/ios).

To verify all three downloads before signing, run `shasum -a 256 -c SHA256SUMS`
on macOS or `sha256sum -c SHA256SUMS` on Linux from this directory.
