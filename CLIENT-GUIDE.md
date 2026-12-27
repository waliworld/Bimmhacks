# Bimmhacks MGU: Client Guide (iDrive 7 & 8)

Look for **v1.33.0-preview.3** beside the Bimmhacks logo. This is a desktop preview. The bundled simulation cannot authorize vehicle writes. Use a qualified workshop for recovery if the car cannot be verified.

Three things, in order, on BMWs with the **MGU head unit (iDrive 7 & 8)**:

1. **Root access** over an ENET cable (one flash per car), with a **coding backup** taken first.
2. **Coding backup & restore** saves the coding values in an `.ncd` file when the read succeeds.
   Flashing erases the coding. **The bundled signer only supports simulation.** If automatic restore
   is selected and unavailable, One-click keeps the backup and stops before flashing.
3. An **on-car App Store** — once it is installed, you browse, install and update every app from the
   car's own screen (RideTube, cluster/HUD maps, IterioDev's car-apps, and your own repo).

The desktop installer has eight tabs. **One-click**, **Root access** and **App Store** share the
**Vehicle details** panel. Check the VIN and head unit before each job. Changing the VIN clears the
backup confirmation and any files selected for comparison. Scroll down to see the **Activity log**. **Credits** lists the contributors.
**Compare files**, **Remote Assistance**, **DME Services** and **OBD Reports** hide the connection panel and log.

## DME Services

Choose the country group and vehicle series to see the relevant BMW service information. BMW TIS and AOS charge for programming access. Bimmhacks stays free. This page cannot check or change the DME lock state. See [licensing, coverage and published fees](docs/DME-SERVICES.md).

## OBD Reports

To review a head-unit backup, select it in **One-click → Backup & restore** and choose **View faults**.
The app opens its saved MGU fault list without contacting the vehicle. The backup remains unchanged.

To review diagnostic scans, open **OBD Reports → Open first report…** and choose a TXT or JSON file.
Choose **Open second report…** to compare a different file. Both reports must identify the same VIN
and module and contain explicit fault lists. The app checks any VIN you entered in **Vehicle details**
and hides the full VIN on the reports page. Files stay on your computer.

- **New** means the code appears only in the second scan.
- **In both** means both scans list that code.
- **Only in first** means the later scan omits that code. This alone cannot confirm a repair.

An empty list means the scan reported no codes. If fault data is missing, the count is unknown.
You can review partial vehicle details individually. Select **Clear reports** when finished.
Changing the VIN also clears both reports.

### Supported report formats

Use UTF-8 files up to 4 MiB with one module and up to 5,000 code entries. The following two
examples can be saved separately and compared. They use simulated vehicle data.

```text
VIN: WBA12345678901234
Module: DME
Engine: B58
Chassis: G20
DTCs: P0301, P0171
```

```json
{
  "vehicle": {"vin": "WBA12345678901234", "module": "DME", "engine": "B58", "chassis": "G20"},
  "dtcs": [{"code": "P0301"}, "P0302"]
}
```

TXT files also accept repeated `DTC` lines or `DTCs: none`. JSON vehicle fields can appear at
the top level or in `vehicle`. Use one top-level fault list named `dtcs`, `fault_codes` or `faults`.
Optional fields include generation and PRG. Bimmhacks head-unit manifests identify their module as MGU.
A DME scan and an MGU backup cannot be compared even if they share a VIN.

> Flashing app and installer developed by **Mr. Wali**. Root tool and Store are open source — see the
> **Credits** tab.

## Remote Assistance

Choose **Get help from a technician** on One-click or open **Remote Assistance** directly.
Select **Windows setup** for the guide. Enter the
portal address first if you have one. Leaving it blank opens the guide on your laptop. You can also
open `assistance/web/index.html` directly from the extracted PC package.

1. **Apps** links to the publishers of Radmin VPN and RemoteUtility. If you have both, choose **Prepare**.
2. **Prepare** covers the laptop, internet connection and vehicle power. Keep your original backup.
3. **Session** lets you check in. On the portal, choose your checklist answers and select **Create number**.
   Share the nine digits privately with your technician. The number expires in five minutes.
   **Deny** closes the request. **Accept and share** sends the three answers. Then select
   **Tell technician I’m ready** to send an update. The local guide offers a message you can copy instead.
4. **Finish** helps you close RemoteUtility and leave the session network in Radmin VPN after the work ends.
   Confirm both steps yourself. You can end the portal session at any time.

The portal controls checklist sharing. Radmin VPN and RemoteUtility manage their own access separately.
Closing Bimmhacks or letting the portal time out leaves those apps running.

## Before you start

- **The PC connected to the car.** For root access this must be a **wired ENET cable** (a BMW
  ENET-to-Ethernet cable). For an already-rooted car you can also use the car's Wi-Fi hotspot.
- **Car parked, ignition on, a battery charger connected.** The screen reloads during installs and
  the head unit may reboot.
- **Windows: run as Administrator** for the root-access step (the launcher offers to relaunch
  elevated). This is needed so Windows uses the car's `169.254.x.x` ENET address.
- **Internet on the PC** the first time (Python/Node.js setup). The **App Store** step also needs
  internet **at the car** (USB Ethernet adapter, LTE stick, tethered phone or Wi-Fi).

## Windows

1. Unzip `Bimmhacks-MGU-Installer-x.y.z.zip` (right-click → *Extract All*).
2. Double-click **`Install Bimmhacks Apps.cmd`**.
   - If Python or Node.js is missing, it offers to install them. Press **Y** and accept.
   - It offers to relaunch as Administrator — say **Y** for the root-access step.
   - If Windows SmartScreen warns, click *More info* → *Run anyway*.

## One-click (everything in one place)

**Recovering from a previous run?** Keep an independent copy of the original JSON, TXT report and matching NCD folder together. The JSON records the CAFD identifiers and versions. It does not contain BMW’s CAFD definition files. Keep any original files from your service tool separately.

1. Check the VIN. Clear **Flash and enable SSH** and select **Restore saved coding**.
2. Select the complete **pre-change** backup under **Backup & restore**. Confirm the filename in **Run all**. An authorized tool or signer is required. The desktop offers backup only if automatic restore is unavailable.
3. One-click saves a separate backup of the current coding. An incomplete current capture, missing CAFD, different version or wrong VIN blocks changes. Keep both sets of files and contact an authorized workshop if recovery is blocked. A new snapshot cannot recreate lost custom coding.
4. **NCD checked** confirms only the local backup. After a restart, verify the original coding and CAFD versions. The Store stays on hold if a restore is pending. With an external tool, check the vehicle in that tool after restart. Its success message alone never completes One-click recovery.

**Already restored the car manually?** After the head unit restarts, select the original
Bimmhacks backup from before the change and choose **Verify**. This read-only check compares
the VIN, coding values and CAFD versions. **Run all** starts a new backup of the current car.
A new backup cannot tell you whether the original settings came back.

**Used BimmerUtility?** Open **Compare files** directly or choose **One-click → Backup & restore → Compare files…**.
Both open the same offline checker. BimmerUtility still handles its own vehicle operations.
If your backup covers multiple modules, pick the same module in both exports. Extract any ZIP archives first.
Select the original NCD and a fresh export from after the restart. The comparison checks the CAFD identifier,
version, coding values, record checksums and declared record counts. A missing record count leaves the result
incomplete. NCD files carry no VIN, so confirm both exports came from the same car. Comparing other file types
only checks whether the bytes match. The comparison never connects to the vehicle or changes either file.

If automatic restore is unavailable or the selected Store step is missing a prerequisite,
the desktop app offers **Back up only?**. Cancel to leave the car and backup folder alone.
Accept to save a new backup and check the exported NCD. The app skips the flash, restore and
Store steps for that run. A snapshot warning means it could not verify a complete NCD.

1. **Wired ENET cable, ignition on, battery charger on.**
2. **Identify car (read-only).** One read fills the **VIN** and the **Head unit** box. iDrive 8 is set to
   **id8-bdc3** (M2 / M3 / M4 / X3M / X4M); for an **X7 LCI, XM or a U-chassis** car change it to **id8-bcp**
   — the variant can't be read from the car.
3. Tick the steps (all on by default): **Back up coding** (always, first) · **Flash + enable SSH** (untick if
   the car is already rooted) · **Restore coding** (writes the `.ncd` back) · **Install the App Store**.
4. **Run all**, read the summary dialog, confirm. It runs in order and **stops at the first problem**. After a
   successful restore and verification, the summary looks like this.
   ```
   DONE    Back up coding - NCD checked (coding-backup-….json)
   DONE    Flash + enable SSH - root SSH on at 169.254.26.51
   DONE    Restore coding - coding-backup-….json (verified after restart)
   DONE    Install App Store - open Apps > Store on the car
   ```
   One-click checks the VIN, CAFD versions, NCD record counts and saved coding data before vehicle changes.
   If a single native export covers only one of several recorded CAFDs, the files remain available for review and changes stop.
   If only version information or JSON coding bytes were saved, the summary stops at **Back up coding**.
   With both Flash and Restore selected, One-click also checks for a compatible restore configuration.
   It rejects the bundled examples and missing executables. This check runs offline. It cannot prove that
   the vehicle will accept the write or that a missing CAFD will return.
5. **Restore coding.** Automatic restore requires a working, authorized coding signer. If the head unit
   already has a CAFD, its version must match before the installer writes. When **Install the App Store** is
   selected, One-click restarts the head unit, reads back the coding and confirms the expected CAFD versions
   again before running the Store step. If you are restoring manually or with an external tool, verify coding
   after restart before installing the Store. Without the Store step, run **Verify coding** after restart.
   Until verification, the summary shows **TO DO**. The `full-setup` command exits with code 3 when
   manual steps remain. A failed or blocked run exits with code 1.

**Backups (right-hand card).** Every coding backup this tool has taken, for every car, newest first.
Choose **Refresh** after moving or changing files. The **Data** column describes what is on disk.

| Data | What it means |
| --- | --- |
| full | The local NCD matches the saved coding bytes and CAFD. Vehicle authorization is still required. |
| external | An external export covers the recorded CAFDs. Confirm its contents with the original tool. New external captures also store a checksum to detect changes to the file. |
| JSON only | The coding bytes were saved without an NCD export. |
| info | The snapshot includes version information only. |
| Check VIN | The backup has no valid vehicle identifier. |
| Check NCD | The file is missing, damaged, unsupported or inconsistent with its manifest. |

Select a row for
**Verify** (read-only comparison of coding bytes and exact CAFD versions) · **Dry run** (writes nothing) · **Restore (needs signer)** — it
refuses a backup from a different VIN, but a wiped/default CAFD (the state right after a flash) is expected
and allowed. The Restore button requires a working authorized signer. **Open folder** shows the manifest,
report and any exported coding files in `coding-backups/`.

Choose **Inspect NCD…** to check a file offline. The app shows the CAFD identifier and version, verifies
the S-record checksums, and reports whether the file declares a record count. Select a backup first to
compare the NCD against its manifest and the coding bytes recorded there. A standalone NCD carries no VIN.

The same inspection is available from the command line. Omit `--backup` to inspect the NCD alone.

```sh
python3 installer/bimmhacks_installer.py inspect-ncd --ncd path/to/file.ncd --backup path/to/backup.json
```

Command line: `python installer/bimmhacks_installer.py full-setup --yes-flash --arch id8-bdc3` (add
`--no-flash` / `--no-store` to skip steps) and `… list-backups`.

## Root access (once per car)

Only needed if the car is **not already rooted**. Already have root SSH and the `id_rsa` key? Pick it
with *Browse* (the IP address is filled in from the key's `connect.txt`).

> ⚠️ **Flashing reprograms the head unit and wipes its coding and BMW Digital Key pairings.**
> Back up the coding first, and plan to re-pair digital keys. This is a one-time step; do not repeat it.

**Back up the coding first.** There are two independent backups under `coding-backups/` — take either or
both:

- **Back up coding** — saves which **CAFD coding versions**, VIN, IP and faults are on the car, and where
  the unit hands it over, the **coding data** as a real **`.ncd`** file (Motorola S-record — the exact
  format E-Sys / BimmerUtility / Autel restore from, byte-for-byte what the head unit holds). This is the
  copy you restore from after a flash. (Some units do not expose the coding; the backup still succeeds as
  the versions snapshot.)
- **Read-only backup** — the root tool's read-only coding backup: it reads the unit's coding store and
  identification twice, verifies them, and writes `coding_MGU.txt` with a `RESTORE.txt` that tells you how
  to put the coding back after a flash (re-code HU_MGU **by vehicle order / "code by FA"** in E-Sys or
  BimmerCode — the reliable way). It never writes to the car.

Having BimmerCode / E-Sys / Autel as a fallback is strongly advised.

Then:

1. Connect the ENET cable, wake the car.
2. Click **Detect VIN** (or type the 17-char VIN), then **Detect head unit** — it reads the car and sets
   the **Head unit** box for you. **This must match the car:** iDrive 7 = **id7**; iDrive 8 = **id8-bdc3**
   (M2 / M3 / M4 / X3M / X4M) or **id8-bcp** (X7 LCI / XM / U-chassis 2-series / X1 / X2). The box starts
   blank on purpose — there is no id7 default. Flashing the **wrong** image can leave the unit stuck on the
   blue programming screen, so the installer **reads the software level and refuses a mismatch** before it
   writes (036.xxx = iDrive 8, 030.xxx and older = iDrive 7).
3. Click **Flash + enable SSH**. **It will not flash without a coding backup:** a dialog asks you to
   either **back it up now** (recommended — it runs the backup above, then flashes) or, if you choose to
   skip, to **confirm a warning** that you already have a backup from BimmerCode / E-Sys / Autel.
4. The unit reboots; this takes a few minutes.
5. When it finishes, the car's SSH key **and** its IP address are filled into the Car panel
   automatically (the root tool reads the head unit's address from the car itself).
   - **Enable (repair)**: re-opens SSH on an already-flashed car whose SSH stopped — no flashing.
   - **Fix refusing key**: only if SSH opens but login is refused (re-flashes, so it forces a backup too).
   - **Fix blue screen**: recovery — if a unit is stuck on the blue programming screen, this leaves
     programming mode and reboots it to normal. No flash, no write.
   - **Check state**: read-only; changes nothing.
   - **Disable**: closes root SSH again.

### Coding restore — the right-hand card

The `.ncd` holds the saved coding values. The head unit's **CAFD** identifies the definition those values
belong to. If E-Sys reports the CAFD missing after a flash, a service operator can restore the matching CAFD
before applying the saved `.ncd`. Vehicle-order coding can rebuild the factory configuration when the backup
contains software information alone. It may leave out custom settings from before the flash.

Automatic restore requires a working, authorized signer. Bimmhacks checks the written coding by reading it back
and checks the head unit's software records for the expected CAFD. The App Store waits if either check fails.
Upstream recommends **E-Sys or ISTA** for service recovery and reports cases where BimmerCode appeared to
succeed while leaving some functions improperly coded.

- **Verify coding** — read-only. Compares each coding DID and every expected CAFD identifier and version to the backup.
- **Dry run** compares the VIN and expected CAFD versions before previewing the saved coding blocks.
  If the CAFD is missing or wiped, the preview stops and lists the required versions. The command line
  returns exit code 3 in this case. A dry run writes nothing and does not test vehicle authorization.
- **Restore coding (needs signer)** — runs the verified write sequence back to the car. It checks the **VIN**
  and refuses a different unit. A wiped/default CAFD (`FFFFFFFF`) can be present before restore. The installer
  reports whether the coding matches on read-back and whether the expected **CAFD** identifiers are present
  afterward. If automatic restore is unavailable, arrange service recovery before flashing.

> **The coding signer.** BMW gates a coding write behind SecurityAccess (`27 02`): the car sends an 8-byte
> **seed** and demands a ~132-byte **signature** over it (`00 00 00 20` + 128 bytes). That is a cryptographic
> signature from BMW's signing credential, **not** a pasteable key and **not** a transform you can reproduce
> from captured seed→key pairs — so the installer holds **no credential**. Instead it **delegates** each seed
> to a signer you configure in `installer/mgu-coding-signer.json`: a local command, or your own signing
> service (see below). The credential lives with that signer, never in the installer or the repo. The rest of
> the protocol (read `22`, write `2E`, the `.ncd` S-record format) is already **verified** and needs no signer.
> `installer/coding-protocol.sample.json` is only for pointing the tool at a *different* ECU's coding DIDs.
>
> Signer config — one of:
> ```json
> {"type": "command", "command": ["mgu-sign", "{seed_hex}"], "encoding": "hex", "timeout": 30}
> {"type": "http", "url": "https://signer.example/sign", "request_field": "seed_hex",
>  "response_field": "key_hex", "headers": {"Authorization": "Bearer …"}, "timeout": 20}
> ```
> The command (or HTTP service) receives the seed hex and returns the full `27 02` payload (the `00 00 00 20`
> prefix + 128 signature bytes) as hex or base64. The file is gitignored; it is never committed or shipped.
>
> The bundled example and a local key file alone cannot authorize a vehicle write. See
> **`installer/signer/README.md`** for the limits of simulation.
>
> **External tools.** One-click supports an existing coding tool configured in
> `installer/mgu-coding-tool.json`. A backup captured by an external tool needs a compatible restore
> tool. Verify the result after restart before installing the Store. See **`installer/external/README.md`**.

## App Store

Installs the on-car **MGU App Store**, so you browse, install and update apps from the car screen
afterwards (**Apps → Store**). The car needs internet for this (see above). Two options sit above the
button, both ticked by default:

- **Renderer** — the graphics part. It draws the Store and other apps with the head unit's graphics
  chip, so they are smooth and get the on-screen keyboard. Without it the Store falls back to simpler
  screens. Leave it ticked.
- **Internet uplink** — gives the car its own internet through a USB Ethernet adapter, an LTE stick,
  phone tethering or Wi-Fi, so the Store can download apps. Untick it only if you will install from a
  USB stick and never need the car online.

1. **Test connection** — it must say *Connection OK*.
2. Click **Install the App Store** and confirm. The installer installs the Store, **restarts the head
   unit** and waits for it to come back (about two minutes — the Store only starts after a restart).
   Then open **Apps → Store** on the car.

Unticked nothing restarts? Click **Restart head unit** next to the install button when you are ready.
It asks the car to restart exactly as the Store's own *Restart head unit* does, and refuses while a
Store install is still running.

**Check cluster / MGU Styles** (read-only) reports on **MGU Styles**, the **phone map on the cluster**
and the **cluster renderer** — handy for the first drives after installing or updating those. It reads
the car only (it changes nothing) and prints `OK` / `NO` verdict lines plus the details in the log.

### Add apps to the Store

The right-hand card adds sources to the on-car Store:

- **idrive7-apps**, the **cluster / HUD maps** (idrive-apps) and **IterioDev's car-apps** are **built
  in** — they appear in the car's Store as soon as it is installed. Nothing to click.
- **Add RideTube (YouTube, unofficial)** — adds the RideTube source to the Store, so it is a normal
  download under **Apps → Store** on the car. RideTube is an unofficial YouTube client for the MGU
  (GPL-3, by JustAnotherPU): it plays over the car's internet, shows the picture **only while parked**,
  and drops to a sound-only view while driving. Not affiliated with YouTube/Google. iDrive 7.
- **Add your repo to the Store** — type a GitHub `owner/repo` and add it as a source. **How to publish
  an app** opens the full guide (`docs/MAKE-YOUR-OWN-APP.md`).

If the Store has not started yet, the head unit is restarted once for you (about two minutes) and the
installer waits for the Store's updater before it adds a source.

**More app repos:** `docs/Store-Sources.pdf` (in this zip) lists the recommended app repos that do
**not** come with the Store, grouped by **iDrive 7 & 8 / iDrive 7 only**. For each one it gives the
exact text to type on the car (**Apps → Store → Settings → Add source**), what to follow (Releases or a
branch), and the repo's link so you can read about it on your PC.

> **First time on a car?** A Store that was installed a minute ago only starts its updater with the
> head unit. If the installer says *the Store's updater is not running yet*, restart the head unit
> (car **Settings**, or power-cycle), wait a minute, and click the button again.

## BeeM-Flash Wireless Bridge

The Wireless Bridge is maintained separately through [BeeM-Flash](https://github.com/waliworld/BeeM-Flash).
The standalone helper and its documentation are in `tools/beem-flash/`.

## Phone instead of a laptop: Bimmhacks Pocket

Bimmhacks Pocket is a **separate package** — a small box (a Raspberry Pi) with an ENET cable. With one
you need no laptop at all:

1. Plug the cable into the car's OBD port, power the box from the car's USB port, ignition on.
2. On your phone, join the Wi-Fi named on the box (e.g. **Bimmhacks-Pocket**) and open the address
   shown on it (Safari: *Share → Add to Home Screen* keeps it as an icon).
3. The page has the same steps: **Root access** (with the same backup confirmation before a flash), the
   **coding backup / restore**, and the **App Store**. The activity log shows what the box is doing; it
   keeps working if the phone's screen goes off.
4. When root access finishes, press **Download key bundle** to keep a copy of the car's SSH key on the
   phone; coding backups can be downloaded from their list.

Building and setting up such a box from a Raspberry Pi is described in `docs/POCKET.md` (it ships in the
`Bimmhacks-Pocket-x.y.z.zip` package).

## macOS / Linux

Install Python 3 and Node.js (macOS: `brew install python node python-tk`; Ubuntu:
`sudo apt install python3 python3-tk nodejs openssh-client`), then double-click
**`Install Bimmhacks Apps.command`** (macOS) or run `./install.sh` (Linux).

Without a window (any OS):

```sh
# root access (ENET cable; once per car)
python3 installer/bimmhacks_installer.py root-status                 # read-only check
python3 installer/bimmhacks_installer.py backup-coding --out coding-backups     # snapshot + real .ncd backup
python3 installer/bimmhacks_installer.py root-flash --vin <17-CHAR-VIN> --confirm-backup   # flash + enable SSH
python3 installer/bimmhacks_installer.py root-enable                 # repair, no flashing

# coding verify / restore (the real write needs the SecurityAccess key; restore the .ncd with Autel / E-Sys otherwise)
python3 installer/bimmhacks_installer.py verify-coding  --backup coding-backups/<backup>.json   # read-only
python3 installer/bimmhacks_installer.py restore-coding --backup coding-backups/<backup>.json --dry-run
python3 installer/bimmhacks_installer.py restore-coding --backup coding-backups/<backup>.json --confirm-restore

# app store + sources
python3 installer/bimmhacks_installer.py store-install --key <id_rsa> --restart     # install the Store, restart the head unit
python3 installer/bimmhacks_installer.py restart-head-unit --key <id_rsa>           # the Store only starts after a restart
python3 installer/bimmhacks_installer.py install-ridetube --key <id_rsa>            # add RideTube (unofficial YouTube)
python3 installer/bimmhacks_installer.py install-idrive-apps --key <id_rsa>         # add cluster/HUD maps
python3 installer/bimmhacks_installer.py install-car-apps --key <id_rsa>            # add IterioDev car-apps (iDrive 8)
python3 installer/bimmhacks_installer.py install-our-apps --key <id_rsa> --repo owner/repo
python3 installer/bimmhacks_installer.py usb-repo --stage /path/to/usb --repo robertnisipeanu/idrive-apps

# which identifiers a logger read from your car (from a Wireshark capture of the ENET link)
python3 installer/pid_capture.py drive.pcapng          # -> drive.pids.json + drive.custom_pids.json
```

The root key is written to `tools/idrive7-8-ssh-root/data/enrollments/<VIN>/id_rsa`.

## Updating

Apps update **from the on-car Store** — open **Apps → Store** on the car. To add new sources or
re-install the Store, run the installer again. Coding backups are kept in `coding-backups/`.

## Troubleshooting

| Message | What to do |
|---|---|
| Root access can't reach the car | Use the **ENET cable** (not Wi-Fi), ignition on. Windows: run as Administrator. |
| *A valid 17-character VIN is needed* | Click **Detect VIN**, or type the VIN from the windshield. |
| *Pick the head unit first* / *HEAD-UNIT MISMATCH — not flashing* | The installer no longer assumes id7. Click **Detect head unit** (it reads the car and sets the box), or pick the right one: **id7** (iDrive 7), **id8-bdc3** (M2/M3/M4/X3M/X4M), **id8-bcp** (X7 LCI / XM / U-chassis). A *mismatch* message means the unit's software says it's the other family — the flash is refused on purpose so the wrong image can't brick it. |
| The head unit is **stuck on the blue programming screen** | A flash that was interrupted or sent the **wrong image** leaves it here. First try **Root access → Fix blue screen** (no write). If that doesn't clear it, re-flash with the **correct Head unit** (Detect head unit, charger on, wired ENET) — a successful matching flash completes the programming. If the correct image is also refused, the unit needs a reprogram in **ISTA / E-Sys**. |
| *MainApp … a version the patch does not know* | This firmware isn't supported yet. Nothing was changed. Contact us. |
| *Could not log in to the head unit* | Do **Root access** first, or *Browse* to the right `id_rsa`. Check the IP and that the car is awake. |
| A setting (e.g. **Wi-Fi**) turns itself off again after the car sleeps | A head-unit setting that will not persist is the classic sign of **incomplete coding after a flash** — the flash wipes the CAFD coding, and a whole-blob restore can leave settings resetting. Re-code **HU_MGU by vehicle order ("code by FA" / VO coding)** in E-Sys or BimmerCode; that is the documented fix. The wireless-bridge helper is **not** the cause on a unit without `hostapd`/`iw` — it never touches the radio there. |
| Coding restore says *do not match* / *refusing* | The car reports a **different VIN**, or a **different real CAFD** (a genuinely different unit/software level) — it will not write. A *wiped/default* CAFD after a flash is **not** a mismatch and is allowed. Make sure it is the same car/unit, or restore with E-Sys/Autel from the saved `.ncd` files. |
| App Store step fails to download | The **car** needs internet (USB Ethernet / LTE / tethered phone / Wi-Fi). |
| *'cryptography' could not be installed* | Run `python -m pip install --user cryptography`, then retry. |
| *Node.js / OpenSSH missing* | Install Node LTS from nodejs.org; Windows OpenSSH: Settings → Apps → Optional features. |
| The Store opens on the car but asks you to restart the MGU, and cannot | A fresh Store only starts after a restart, and its own restart button needs it running. In the installer open **App Store** and click **Restart head unit** (about two minutes). Still no luck: switch the ignition off and on, or hold the volume knob for about 30 seconds until the screens restart. |
| *An install is still running on the head unit* | The restart was refused on purpose so it cannot cut an install short. Wait a minute or two and try again. |
| The App Store install **refuses for coding** (missing / default / invalid) | The Store's own installer will **not** run while the head unit's coding is wiped — normal straight after a flash. The installer now reads the car and tells you which it is. **The usual fix:** restore the coding (code **HU_MGU by vehicle order / "code by FA"** in E-Sys/BimmerCode, or the saved `.ncd`), then **fully power-cycle the head unit** — ignition off and on, or hold the volume knob ~30s; the check reads an in-memory copy that only refreshes on a real power cycle, so the soft **Restart head unit** button may not be enough — and run **App Store → Install** again. **If you have already restored and restarted** and the car screen shows its normal entertainment sources and widgets, an older / **base** unit can have its coding store *misread* by the check: press **Diagnose coding** to confirm, then **Install anyway (coding already restored)** to skip the check. |
| *This does not look like an MGU … (no `/var/opt/public/oap/oap_*` folder)* | **Test connection** / the bridge now accepts **any** MainApp folder (base units can use a different one, e.g. `oap_13050` instead of `oap_12201`). If you still see this, the unit is **not rooted yet** — do **Root access** first — or it genuinely has no app platform. |
| *The head unit did not answer on SSH again* | Give it a few more minutes. If it is up on the car but SSH stays closed, use **Root access → Enable (repair)** (no flashing). |

## Credits

Root access uses [idrive7-8-ssh-root](https://github.com/cauliflowermossgrape/idrive7-8-ssh-root)
(public domain). The App Store is [mgu-store](https://github.com/robertnisipeanu/mgu-store) by Robert
Nisipeanu and IterioDev (GPL-3.0). Apps installed from the Store — MGU Custom Apps (cauliflowermossgrape,
MIT), idrive-apps (Robert Nisipeanu, GPL-3.0), car-apps (IterioDev, PolyForm Strict), RideTube
(JustAnotherPU, GPL-3.0), Doom (GPL-2.0) — keep their own authors and licences. Charge for your
installation service and support, credit the originals, and tell clients the apps themselves are free.
