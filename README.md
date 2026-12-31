# Bimmhacks for BMW iDrive 7 & 8

**Desktop v1.33.1** combines the recovery checks, **OBD Reports** and **DME Services** in one window.
This point release re-syncs the bundled root tool for more reliable ENET auto-discovery on Windows
(and a clearer message when no car is found). **View faults** opens the selected One-click backup.
The [offline report viewer](CLIENT-GUIDE.md#obd-reports) compares TXT and JSON scans from the same VIN and module.
Bimmhacks remains free. The [BMW service guide](docs/DME-SERVICES.md) explains official programming coverage and fees. No DME unlock or new native coding write is included.
Look for the version beside the Bimmhacks logo. If you see the older interface, check which folder
your shortcut opens. An earlier download stays at its original version.

**Pocket for iPhone and iPad · 0.2.1, build 4**

[Download unsigned IPA](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Bimmhacks-Pocket-0.2.1-unsigned.ipa) ·
[Offline test kit](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Pocket-0.2.1-Test-Kit.zip) ·
[Xcode project](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/Pocket-iOS-0.2.1-Xcode.zip) ·
[Developer handoff](POCKET-HANDOFF.md) · [Checksums](https://raw.githubusercontent.com/waliworld/Bimmhacks/297cf51fd4b5bf3bb5d6a6c03d1ebf2d9c7b1868/downloads/ios/0.2.1/SHA256SUMS)

Sign the IPA locally before installing on iOS or iPadOS 16+. Open **Home → Try a sample comparison**
without an adapter. The native app reads the MGU VIN and faults and reviews existing backups.
It cannot install the Store, enable SSH, capture coding or restore it. See the [native guide](ios/README.md).

The [Recovery 1.32.0 release](https://github.com/waliworld/Bimmhacks/releases/tag/recovery-v1.32.0)
is an optional standalone checker. The desktop app already includes the checker and the redesign.
Skip the old patch. **BimmerUtility** remains a separate product. You can compare its NCD exports here.

A clean one-window tool for BMW **MGU head units (iDrive 7 & 8)** that a client runs on their own PC.
It brings vehicle setup, coding backups, App Store management and technician assistance into one window.
**Flashing app and installer developed by Mr. Wali**; the root tool and Store are open source (see the
Credits tab). Apps are **not** built on the PC: once the on-car Store is installed, every app installs
from the car's own screen.

- **Root access** — back up the coding, then enable root SSH over an ENET cable with the bundled
  [idrive7-8-ssh-root](https://github.com/cauliflowermossgrape/idrive7-8-ssh-root) tool (one flash
  per car; it writes the car's SSH key the rest of the flow uses). A flash **wipes the coding**, so
  **Flash + enable SSH forces a coding backup first**: it offers to take one now, and if you skip it you
  must confirm, in a warning, that you already have a backup from another tool. A unit stuck on the blue
  programming screen is recovered with **Fix blue screen** (the root tool's `exit-prog`, no flash).
- **Coding backup** — two independent backups, your choice:
  - **Back up coding** — reads the CAFD coding versions, VIN, faults and, where the unit hands it over, the
    coding data itself as a real **`.ncd`** (Motorola S-record — byte-for-byte what the head unit holds, the
    format used by coding tools). Verify and Dry run are read-only. Restore requires vehicle authorization.
    The bundled signer supports simulation only. A saved NCD and a matching CAFD are separate requirements
    for recovering custom values.
  - **Read-only backup** — the root tool's read-only coding backup: scans the coding store
    (0x3000-0x3FFF) + identification, reads twice and verifies, and writes `coding_MGU.txt` +
    a `RESTORE.txt` that steers restore to VO / code-by-FA re-coding. It never writes to the car.
  - Keep BimmerCode / E-Sys / Autel ready: they hold the coding credential, and a wrong coding write can
    leave the HMI partly-coded.
- **App Store** — install the on-car [mgu-store](https://github.com/robertnisipeanu/mgu-store) (its
  renderer and internet uplink), restart the head unit so it comes up, and add **RideTube** (and your
  own GitHub repo) to the Store's sources in one click. From there the client browses, installs and
  updates apps from the car screen — including Robert Nisipeanu's
  [idrive-apps](https://github.com/robertnisipeanu/idrive-apps) and
  [IterioDev's car-apps](https://github.com/IterioDev/car-apps), built-in Store sources.
- **Credits** — the people behind every part.
- **Remote Assistance → Windows setup** guides customers through preparation and disconnection
  for appointments using Radmin VPN and RemoteUtility. It works locally or alongside the self-hosted
  portal, where one enrolled technician can receive an approved checklist and readiness update.
  See the [setup and testing guide](assistance/README.md).

**Pocket box for Safari and Android** runs the desktop engine on a Raspberry Pi connected
to ENET. Its browser interface and downloads are separate from the native iPhone app.
See the [Pocket box guide](docs/POCKET.md).

![Installer window](installer/screenshot.png)

### A tour of the window

<table>
<tr>
<td width="50%"><img src="installer/screenshots/01-one-click.png" alt="One-click"><br><sub><b>One-click.</b> Identify the car, choose the steps, and click Run all. The flash wipes the coding. Use the backup list to verify or recover your coding.</sub></td>
<td width="50%"><img src="installer/screenshots/02-root-access.png" alt="Root access"><br><sub><b>Root access.</b> The same steps one button at a time: back up the coding, detect the head unit, flash + enable SSH; Fix blue screen; the coding-restore card on the right.</sub></td>
</tr>
<tr>
<td width="50%"><img src="installer/screenshots/03-app-store.png" alt="App Store"><br><sub><b>App Store.</b> Install the on-car Store and restart the head unit; Diagnose coding / Install anyway; add RideTube or your own repo as a source.</sub></td>
<td width="50%"><img src="installer/screenshots/04-credits.png" alt="Credits"><br><sub><b>Credits.</b> The people and projects behind every part.</sub></td>
</tr>
<tr>
<td width="50%"><img src="installer/screenshots/06-compare-files.png" alt="Compare files"><br><sub><b>Compare files.</b> Check a pair of NCD exports from the same module or compare two other files byte for byte. Both files stay on your computer.</sub></td>
<td width="50%"><img src="installer/screenshots/05-remote-assistance.png" alt="Get help from your technician"><br><sub><b>Remote Assistance.</b> Open the Windows guide or share a checklist with your technician. The portal keeps your VIN, files and activity log private.</sub></td>
</tr>
<tr>
<td width="50%"><img src="installer/screenshots/07-obd-reports.png" alt="Example JSON report comparison"><br><sub><b>OBD Reports.</b> Compare saved fault codes for the same vehicle and module offline.</sub></td>
<td width="50%"><img src="installer/screenshots/08-dme-services.png" alt="BMW factory service information"><br><sub><b>DME Services.</b> Check factory service options by region and vehicle series.</sub></td>
</tr>
</table>

The desktop installer has eight tabs. On smaller screens, the cards stack and the navigation stays visible while you scroll.

- **One-click.** **Identify car** (read-only) fills the VIN and the head unit from one status read. Tick what
  to do and choose **Run all**. The installer requires a new checked backup before a flash, coding restore
  or App Store installation. It uses the same checks as the individual actions
  (backup gate, head-unit mismatch refusal, CAFD+VIN match on restore). It stops at the first problem and
  lists what is done and what is left. A flash requires a new, intact `.ncd` for the selected VIN. Automatic
  coding restore needs an authorized signer or compatible coding tool. **The bundled signer is for
  simulation only.** If automatic restore is unavailable or a required Store program is missing,
  the desktop app offers **Back up only?** before starting. A backup-only run skips all vehicle changes.
  With Flash off and Restore on, select the original backup in the list. The new backup preserves the
  current state separately. One-click refuses incomplete NCD sets, mismatched VINs or CAFD versions and
  changes to the original during recovery. The CLI requires `--backup <original.json> --confirm-restore`
  for this recovery path. Without an original it leaves restore pending.
  To check a manual recovery, select the original backup and choose **Verify**. One-click marks native restore complete only after
  checking the coding and CAFD versions after restart. Manual verification remains pending when the Store
  step is omitted or an external tool handles restore. The CLI returns 3 when manual steps remain. The
  **Backup & restore** panel lists backups for all cars. **Compare files…** opens the comparison tab.
  For manual recovery, upstream recommends E-Sys or ISTA. A saved `.ncd` can restore the original coding
  values once the matching CAFD is present. Command line:
  `full-setup --yes-flash [--arch …] [--no-flash] [--no-restore] [--no-store]` and `list-backups`.
- **Compare files** works offline without a car. Select exports from the same vehicle and module.
  **Clear files** resets both selections. You can also run the checker alone with `python installer/backup_compare.py`.
- **Root access.** Detect the VIN by broadcast, **back up the coding** over ENET, then **Flash + enable
  SSH** — which forces a backup first (take one now, or confirm a warning that you have one from another
  tool). **Fix blue screen** recovers a unit stuck in programming mode. The card on the right is the
  **coding restore** card with Verify, Dry run and Restore. A write requires an authorized signer.
- **App Store.** Install the on-car MGU **App Store** (its renderer and internet uplink, each explained),
  and the installer restarts the head unit for you so the Store comes up. Add **RideTube** (and your own
  repo) to it in one click — from there every app installs on the car, from the Store.
- **OBD Reports** compares two saved scans. Select **View faults** on a One-click backup to review
  recorded head-unit faults. The app distinguishes missing data from a scan with zero faults.
- **DME Services** shows BMW service information by region and vehicle series.
- **Credits** lists contributors and licenses.
- **Remote Assistance** opens the Windows setup guide and portal links. Choose **Get help from a technician**
  on One-click to jump to this tab. See the [client guide](CLIENT-GUIDE.md#remote-assistance) for sharing and disconnecting.

The screenshots use simulated data on Linux. Windows uses Segoe UI and native dialogs. Regenerate the desktop screenshots with `installer/tests/desktop_shots.py`
(needs `python3-tk`, Xvfb and ImageMagick).

## Backing up the coding

There are two independent coding backups in `coding-backups/`, and you can take either or both:

- **Back up coding** — the CAFD coding versions, VIN, IP and faults, and where the unit hands it over, the
  coding data itself as a real **`.ncd`** (Motorola S-record — byte-for-byte what the head unit holds, the
  format **E-Sys / BimmerUtility / Autel** restore from). This is *the coding to write back* after a flash.
  Use Verify and Dry run for read-only checks. The Restore button requires an authorized signer.
- **Read-only backup** (the root tool's preflight) — scans the coding store (DID 0x3000-0x3FFF) and
  identification, reads twice and compares, and writes `coding_MGU.txt` with a `RESTORE.txt` that steers
  restore to **VO / code-by-FA re-coding** in E-Sys or BimmerCode (the dependable path — a whole-blob
  write-back can leave settings resetting, upstream issue #10). It never writes to the car.

**Flashing forces a backup**: *Flash + enable SSH* offers to take the `.ncd` backup now, and if you skip it
you must acknowledge a warning that you already have a backup from BimmerCode / E-Sys / Autel. A wrong
coding write can leave the HMI partly-coded, so keep E-Sys / Autel ready as the fallback.

**Restore** compares the VIN and installed CAFD versions against the backup before a write.
A wiped or absent CAFD can pass this initial check. Always verify recovery after restart, including
every expected CAFD version and saved coding block. Whether a write can re-establish a wiped CAFD
on a particular head unit remains unverified. **Verify** and **Dry run** never write.

For a **full handoff**, you can instead point the installer at your own coding tool
(`installer/mgu-coding-tool.json`): one-click auto-invokes it to do the whole backup and/or restore and
waits. An external capture requires a compatible external restore tool. A configuration check alone cannot
establish that the vehicle will accept a write. See `installer/signer/README.md` and `installer/external/README.md`.

## What's in this repository

| Path | What |
|---|---|
| `Install Bimmhacks Apps.cmd` | **Windows:** double-click. Installs Python + Node.js (winget) if needed, offers to elevate, opens the window |
| `Install Bimmhacks Apps.command` / `install.sh` | macOS / Linux launcher |
| `installer/bimmhacks_installer.py` | the installer (window + command line), Python standard library + `cryptography` for root access |
| `installer/coding_backup.py` | the coding engine: snapshot + NCD backup / verify / restore over ENET |
| `installer/windows/bootstrap.ps1` | the Windows prerequisite / elevation check behind the `.cmd` |
| `ios/`, `downloads/ios/` | Native iPhone and iPad source, tests and versioned downloads |
| `installer/make_client_package.py` | builds the two client zips (PC installer + Pocket box) |
| `installer/pocket_server.py`, `installer/pocket/` | Bimmhacks Pocket: the box server + phone page (shipped in the Pocket zip) |
| `tools/idrive7-8-ssh-root/` | the root-access tool (public domain) |
| `tools/mgu-store/` | the on-car App Store installer (`mgu-install.js`, GPL-3.0) |
| `tools/beem-flash/` | the standalone BeeM-Flash wireless-bridge helper and probes (MIT) |
| `idrive7-apps/` | app sources & tools (not shipped in either zip — apps install from the on-car Store) |
| [CLIENT-GUIDE.md](CLIENT-GUIDE.md) | step-by-step guide for clients (goes into the PC zip) |
| [docs/Store-Sources.pdf](docs/Store-Sources.pdf) | recommended app repos not bundled with the Store: the exact text to add each on the car, by iDrive 7 / 8, with links (PC zip). Built from `docs/store-sources.json` by `installer/make_store_sources_pdf.py` |

## Making the packages for clients

The PC installer and the Pocket box are **separate releases** — a change to one never holds up the other:

```sh
python3 installer/make_client_package.py          # both zips, into dist/
python3 installer/make_client_package.py --pc      # only the PC installer
python3 installer/make_client_package.py --pocket  # only the Pocket box
# -> dist/Bimmhacks-MGU-Installer-<version>.zip   the desktop app (no Pocket code, no BMW SDK, no keys)
# -> dist/Bimmhacks-Pocket-<version>.zip          the Raspberry Pi box (server + phone page + engine)
```

Only successful *Actions → Client installer package* builds provide current ZIP artifacts.
Check the version in the file name against the version in the desktop header. The workflow checks
that neither ZIP carries a BMW SDK or client SSH key and that the PC ZIP has no Pocket code. Send the
PC zip with [CLIENT-GUIDE.md](CLIENT-GUIDE.md); the client unzips it and double-clicks
`Install Bimmhacks Apps.cmd`. The Pocket zip goes onto the box — see [docs/POCKET.md](docs/POCKET.md).

## Command line

```sh
python3 installer/bimmhacks_installer.py backup-coding --out coding-backups        # our NCD backup
python3 installer/bimmhacks_installer.py preflight-coding --out coding-backups     # the root tool's read-only coding backup
python3 installer/bimmhacks_installer.py verify-coding --backup <backup.json>      # read-only: does the car match?
python3 installer/bimmhacks_installer.py restore-coding --backup <backup.json> --dry-run   # show, write nothing
python3 installer/bimmhacks_installer.py restore-coding --backup <backup.json> --confirm-restore  # EXPERIMENTAL write-back
python3 installer/bimmhacks_installer.py root-flash --vin <VIN> --confirm-backup   # enable root SSH (ENET); refuses without the flag
python3 installer/bimmhacks_installer.py root-exit-prog --ip <ip>   # recovery: leave programming mode (stuck blue screen); no flash
python3 installer/bimmhacks_installer.py base-identity --out base-profiles   # read-only BTLD / HWEL / SVK readout + saved profile (for odd units)
python3 installer/bimmhacks_installer.py store-install --key <id_rsa> --restart    # install the App Store, restart the head unit
python3 installer/bimmhacks_installer.py restart-head-unit --key <id_rsa>          # restart it (the Store only starts after one)
python3 installer/bimmhacks_installer.py install-ridetube --key <id_rsa>           # add RideTube to the Store's sources
python3 installer/bimmhacks_installer.py install-idrive-apps --key <id_rsa>        # add cluster/HUD maps as a Store source
python3 installer/bimmhacks_installer.py install-our-apps --key <id_rsa> --repo owner/repo
python3 installer/pid_capture.py drive.pcapng                                      # identifiers a logger read (Wireshark capture)
```

## Requirements on the client PC

- Windows 10/11 (or macOS / Linux)
- Python 3.6+ with Tk; Node.js 14+ (the Windows launcher offers to install both)
- OpenSSH client (built into Windows 10/11, macOS, Linux)
- `cryptography` Python package for root access (installed on demand)
- an **ENET cable** for root access; the car parked, ignition on, charger connected
- internet **at the car** for the App Store step

## Credits and licence

- **Flashing app & Bimmhacks installer:** developed by **Mr. Wali**.
- Custom apps: **cauliflowermossgrape**, MIT — <https://github.com/cauliflowermossgrape/idrive7-apps>
- Root tool: **idrive7-8-ssh-root** by cauliflowermossgrape, public domain (Unlicense)
- App Store: **mgu-store** by Robert Nisipeanu and IterioDev, GPL-3.0 (`tools/mgu-store/LICENSE`)
- idrive-apps (cluster / HUD maps): Robert Nisipeanu and contributors, GPL-3.0
- car-apps (iDrive 8 apps & tools): IterioDev, PolyForm Strict 1.0.0 (not vendored — installed from
  its own repo through the Store)
- Doom app: GPL-2.0, source in `idrive7-apps/third_party/`

Keep each tool's licence and the credits the installer shows (Credits tab). The apps' authors ask
that nobody sell the apps as their own work: charge for your installation service and support, credit
the originals, and tell clients the apps themselves are free. BMW's SDK is never redistributed.
