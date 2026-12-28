# Bimmhacks Pocket for iPhone and iPad

This standalone SwiftUI app targets iOS 16 and later. It connects over Wi-Fi to a local ENET gateway.
It needs no Pocket box, browser, desktop service or internet connection during a read.

Version 0.2.1 supports **read-only MGU diagnostics** with an MHD Red ENET adapter. It reads the
head unit's VIN and stored fault codes. It can open a Bimmhacks JSON backup manifest, compare fault
lists and export a JSON report for the desktop OBD Reports tab. A report contains no coding data.
This app cannot write to the car, clear faults, install software, or back up or restore coding.
Physical adapter and vehicle compatibility still need verification.

## Install a development build

- **From an IPA** — Download the **Bimmhacks-Pocket-iPhone-unsigned** artifact from a successful
  **Pocket iPhone** GitHub Actions run and extract the outer ZIP. Import `Pocket-unsigned.ipa`
  into your usual iOS signing tool, sign it with your own Apple development identity and install
  it on your registered iPhone or iPad. Keep credentials and signing keys on your own computer.
  Opening the unsigned IPA in Safari or Files alone cannot install it.
- **From source on a Mac** — Open `Pocket.xcodeproj` in Xcode 16 or later. Select the Pocket
  target, enable automatic signing in **Signing & Capabilities**, choose your team and use a unique
  bundle identifier if required. Select your connected device and press Run. Follow iOS prompts for
  Developer Mode and trust. A free Personal Team build normally needs to be signed again after seven days.

## Start without Wi-Fi

Pocket opens on **Home**. Tap **Try a sample comparison** to switch between complete and
partial scans using fictional data. These examples never replace your own reports.

- **Vehicle** holds the Wi-Fi setup, live VIN and fault read, and report export.
- **Reports** opens JSON and TXT files and compares fault lists. A report opened from Files
  goes directly here. If the file includes a manifest, tap **Review backup contents**.
- **Backups** checks an existing backup. It keeps its own selection, so inspecting a new
  backup leaves your comparison in Reports intact. **Use as report reference** explicitly
  replaces the reference with that backup when it contains a fault list.

## First connection

1. Park safely, plug the red MHD ENET adapter into OBD and switch on the ignition. Close other
   diagnostic apps. In **Settings → Wi-Fi** join your adapter's network. Stay on it even
   if iOS says it has no internet.
2. Open **Pocket → Vehicle**. Wi-Fi availability alone cannot identify the adapter. Check the ENET address.
   If iOS supplies a local router, Pocket suggests it. A bridge may instead require a different
   address specified by the adapter supplier. Enter only the confirmed ENET IPv4 address.
3. Tap **Read VIN and faults** and allow **Local Network** when prompted. Keep Pocket in the foreground.
   If access was denied, check **Settings → Privacy & Security → Local Network**.
4. Check the last seven VIN characters against the car. A successful VIN read and an unavailable
   fault list are possible together. Missing data is never counted as zero. **Last read** is a
   timestamped result, not a persistent connection.

A compatible adapter must forward BMW ENET traffic to a gateway on the phone's local Wi-Fi subnet.
The app contacts just the address you confirm. It sends no network discovery broadcasts and needs
no multicast, Wi-Fi identity or location entitlement. If the adapter requires a dedicated app or
does not expose a compatible local gateway, the connection may fail.

## Reports and privacy

- **Save report** writes a JSON file with the full VIN and available fault codes. Choose
  **On My iPhone** for a local copy. Review the file before sharing it.
- **Open JSON or TXT** works offline. You can also open a local report with Pocket from Files.
  Choose a reference and tap **Open second file** or compare with your last live read.
  Use single-module MGU reports with a 17-character VIN. Each file can be up to 4 MiB.
  Partial reads have no fault count and cannot be compared. Older files may omit scan coverage.
  An absent code alone cannot confirm a repair.
- For a Bimmhacks backup ZIP, tap the ZIP in Files to extract it and select **Backups → Open backup JSON**.
  Review the CAFD IDs and tap **Check NCD files**. Select all listed files together (up to 64).
  Pocket matches filenames, requires nonempty files and compares SHA-256 values when supplied.
  A names-only check cannot detect changed contents. Neither check authenticates the manifest or
  establishes that the coding can be restored.
- **Clear session** discards the displayed reports without deleting saved files. The app has no
  analytics, cloud service or account. It never uploads reports.

## Development

Run `swift test` in this directory for the offline parser, address and comparison tests.
From the repository root, run **python3 ios/Checks/model_checks.py** with Swift installed to test
file selection and interruption handling with a simulated adapter.
On macOS with Xcode installed, `bash build-ipa.sh` builds the device binary and packages
`build/Pocket-unsigned.ipa`. The GitHub workflow checks desktop interoperability and verifies
the arm64 binary, device families, document types and local network usage description. It also
launches Pocket on iPhone and iPad simulators and exercises offline navigation on iPhone. No signing credentials are stored in CI.
