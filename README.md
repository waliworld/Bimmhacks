# Bimmhacks: root access, coding backup & the on-car App Store (iDrive 7 & 8)

A clean one-window tool for BMW **MGU head units (iDrive 7 & 8)** that a client runs on their own PC.
It does three things — the three that work reliably on a real car — and bundles the tools for each.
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
  - **Back up coding** — our NCD backup: reads the CAFD coding versions, VIN, faults and, where the unit
    hands it over, the per-CAFD coding data (NCD) as E-Sys-compatible `.ncd` files. These feed the
    **experimental restore** card (Verify / Dry run / Restore, gated, read-back verified) that can write
    the coding back.
  - **Read-only backup** — the root tool's read-only coding backup: scans the coding store
    (0x3000-0x3FFF) + identification, reads twice and verifies, and writes `coding_MGU.txt` +
    a `RESTORE.txt` that steers restore to VO / code-by-FA re-coding. It never writes to the car.
  - Keep BimmerCode / E-Sys / Autel ready: a wrong coding write can leave the HMI partly-coded, and VO
    re-coding is the dependable restore.
- **App Store** — install the on-car [mgu-store](https://github.com/robertnisipeanu/mgu-store) (its
  renderer and internet uplink), restart the head unit so it comes up, and add **RideTube** (and your
  own GitHub repo) to the Store's sources in one click. From there the client browses, installs and
  updates apps from the car screen — including Robert Nisipeanu's
  [idrive-apps](https://github.com/robertnisipeanu/idrive-apps) and
  [IterioDev's car-apps](https://github.com/IterioDev/car-apps), built-in Store sources.
- **Credits** — the people behind every part.

**No laptop? Bimmhacks Pocket** is the phone version, released as its **own** package: a small box (a
Raspberry Pi) on the ENET cable runs the same engine and serves a lightweight page over its own Wi-Fi —
root access, the coding backup/restore and the App Store from an iPhone or Android, with the same safety
gates. Build and use: [docs/POCKET.md](docs/POCKET.md) (`installer/pocket_server.py`,
`installer/pocket/setup-box.sh`).

![Installer window](installer/screenshot.png)

### A tour of the window

<table>
<tr>
<td width="50%"><img src="installer/screenshots/01-one-click.png" alt="One-click"><br><sub><b>One-click.</b> Identify the car, tick the steps, Run all: backup → flash → restore coding → App Store. Every backup for every car on the right, with Verify / Dry run / Restore.</sub></td>
<td width="50%"><img src="installer/screenshots/02-root-access.png" alt="Root access"><br><sub><b>Root access.</b> The same steps one button at a time: back up the coding, detect the head unit, flash + enable SSH; Fix blue screen; the coding-restore card on the right.</sub></td>
</tr>
<tr>
<td width="50%"><img src="installer/screenshots/03-idrive7-base.png" alt="iDrive 7 Base"><br><sub><b>iDrive 7 Base.</b> Early / base MGU units: a read-only identity diagnostic and a gated, experimental force-root — separate from the verified path.</sub></td>
<td width="50%"><img src="installer/screenshots/04-app-store.png" alt="App Store"><br><sub><b>App Store.</b> Install the on-car Store and restart the head unit; Diagnose coding / Install anyway; add RideTube or your own repo as a source.</sub></td>
</tr>
<tr>
<td width="50%"><img src="installer/screenshots/05-wireless-bridge.png" alt="Wireless Bridge"><br><sub><b>Wireless Bridge.</b> Deploy the BeeM-Flash root helper and run its read-only probes (experimental; access-code gated).</sub></td>
<td width="50%"><img src="installer/screenshots/06-credits.png" alt="Credits"><br><sub><b>Credits.</b> The people and projects behind every part.</sub></td>
</tr>
</table>

Six tabs. **One-click** does the whole job from one screen; the other tabs are the same steps one at a time:

- **One-click.** **Identify car** (read-only) fills the VIN and the head unit from one status read. Tick what
  to do and **Run all**: it backs up the coding, flashes + enables SSH, writes the coding back, restarts the
  head unit and installs the App Store — in that order, through the same guarded actions as the single
  buttons (backup gate, head-unit mismatch refusal, VIN + CAFD match on restore). It stops at the first
  problem and lists what is done and what is left. A backup that holds only coding *versions* (no coding
  data) is never "restored": that step becomes a to-do (code by FA) and the Store waits for it. The
  **Backups** list on the right holds every backup for every car, with Verify / Dry run / Restore / Open
  folder. Command line: `full-setup --yes-flash [--arch …] [--no-flash] [--no-restore] [--no-store]` and
  `list-backups`.
- **Root access.** Detect the VIN by broadcast, **back up the coding** over ENET, then **Flash + enable
  SSH** — which forces a backup first (take one now, or confirm a warning that you have one from another
  tool). **Fix blue screen** recovers a unit stuck in programming mode. The card on the right is the
  experimental **coding restore** — Verify / Dry run / Restore, which can write the captured coding (NCD)
  back after a flash and read it back to check.
- **iDrive 7 Base.** For the earliest MGU iDrive 7 units (e.g. pre-LCI F90 M5, 2019-2020) where root does
  not take. They share the **same supported bootloader** (BTLD `00003F36`) as the verified cars — so the
  flash is *not* refused — but their MGU **hardware** (HWEL, e.g. `00005F34` vs `00009537`) and **software
  level** (`016.018` vs `030.016`) are older, which is what stops root. **Identify unit** (read-only) shows
  the HWEL and software level and compares them to the verified car, saving a profile. This tab is fully
  separate and never changes how the verified cars (2023 G87 iDrive 8, 2023 X3M40i iDrive 7) are rooted.
- **App Store.** Install the on-car MGU **App Store** (its renderer and internet uplink, each explained),
  and the installer restarts the head unit for you so the Store comes up. Add **RideTube** (and your own
  repo) to it in one click — from there every app installs on the car, from the Store.
- **Wireless Bridge.** Deploy the [BeeM-Flash](https://github.com/waliworld/BeeM-Flash) wireless-bridge
  root helper to a rooted unit (so a phone / xHP can reach the car *through* the MGU over Wi-Fi), and run
  its read-only probes (AP capability, and a car-side network / reachability probe) for testing and
  development. Experimental and for your own car: the bridge is **off by default** and is enabled on the
  car with its own consent gates — the installer only deploys the helper and runs the probes. While it is
  in testing the tab is **access-code gated** (owner sets the code with `bridge-set-code`), so only
  invited testers can open it.
- **Credits.**

The hero shot was taken on Linux against the test suite's fake car (no real car), so Windows shows the
same window in Segoe UI with its native dialogs. Regenerate it with `installer/tests/desktop_shots.py`
(needs `python3-tk`, Xvfb and ImageMagick).

## Backing up the coding

There are two independent coding backups in `coding-backups/`, and you can take either or both:

- **Back up coding** (our NCD backup) — the CAFD coding versions, VIN, IP and faults, and where the unit
  hands it over, the per-CAFD coding data (NCD) as E-Sys-compatible `.ncd` files. This is *the coding to
  write back* for the experimental restore card, which stays exactly as it was: write back the NCD it
  read, gated on a CAFD-versions-and-VIN match, a typed confirmation, with Verify / Dry run (never write)
  and a read-back check.
- **Read-only backup** (the root tool's preflight) — scans the coding store (DID 0x3000-0x3FFF) and
  identification, reads twice and compares, and writes `coding_MGU.txt` with a `RESTORE.txt` that steers
  restore to **VO / code-by-FA re-coding** in E-Sys or BimmerCode (the dependable path — a whole-blob
  write-back can leave settings resetting, upstream issue #10). It never writes to the car.

**Flashing forces a backup**: *Flash + enable SSH* offers to take the NCD backup now, and if you skip it
you must acknowledge a warning that you already have a backup from BimmerCode / E-Sys / Autel. A wrong
coding write can leave the HMI partly-coded, so keep E-Sys / Autel ready as the fallback.

The **restore** is experimental and safe-by-construction: it only ever writes back the exact NCD it
read, only to the coding identifiers it read, gates on a CAFD-versions-and-VIN match, requires a typed
confirmation, and reads every block back to verify. **Verify** and **Dry run** never write. Even so, a
coding write can leave the HMI partly-coded, so keep BimmerCode / E-Sys / Autel ready as the fallback
(the `.ncd` files load straight into E-Sys). The flash still refuses until you confirm you have a
backup — from this tool, BimmerCode, E-Sys or Autel.

## What's in this repository

| Path | What |
|---|---|
| `Install Bimmhacks Apps.cmd` | **Windows:** double-click. Installs Python + Node.js (winget) if needed, offers to elevate, opens the window |
| `Install Bimmhacks Apps.command` / `install.sh` | macOS / Linux launcher |
| `installer/bimmhacks_installer.py` | the installer (window + command line), Python standard library + `cryptography` for root access |
| `installer/coding_backup.py` | the coding engine: snapshot + NCD backup / verify / restore over ENET |
| `installer/windows/bootstrap.ps1` | the Windows prerequisite / elevation check behind the `.cmd` |
| `installer/make_client_package.py` | builds the two client zips (PC installer + Pocket box) |
| `installer/pocket_server.py`, `installer/pocket/` | Bimmhacks Pocket: the box server + phone page (shipped in the Pocket zip) |
| `tools/idrive7-8-ssh-root/` | the root-access tool (public domain) |
| `tools/mgu-store/` | the on-car App Store installer (`mgu-install.js`, GPL-3.0) |
| `tools/beem-flash/` | the BeeM-Flash wireless-bridge root helper + probes (MIT); deployed by the Wireless Bridge tab |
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

GitHub Actions builds both zips on every push (*Actions → Client installer package → artifacts*), and
checks that neither carries a BMW SDK or client SSH key and that the PC zip has no Pocket code. Send the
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
python3 installer/bimmhacks_installer.py base-identity --out base-profiles   # iDrive 7 Base: read-only BTLD / SVK readout + profile
python3 installer/bimmhacks_installer.py base-root --vin <VIN> --confirm-backup   # iDrive 7 Base: EXPERIMENTAL force-root (brick risk)
python3 installer/bimmhacks_installer.py store-install --key <id_rsa> --restart    # install the App Store, restart the head unit
python3 installer/bimmhacks_installer.py restart-head-unit --key <id_rsa>          # restart it (the Store only starts after one)
python3 installer/bimmhacks_installer.py install-ridetube --key <id_rsa>           # add RideTube to the Store's sources
python3 installer/bimmhacks_installer.py install-idrive-apps --key <id_rsa>        # add cluster/HUD maps as a Store source
python3 installer/bimmhacks_installer.py install-our-apps --key <id_rsa> --repo owner/repo
python3 installer/bimmhacks_installer.py bridge-probe --key <id_rsa>               # read-only: can this unit host a Wi-Fi AP?
python3 installer/bimmhacks_installer.py bridge-install --key <id_rsa>             # deploy the BeeM-Flash bridge helper (root service)
python3 installer/bimmhacks_installer.py bridge-car-probe --key <id_rsa>           # read-only car-side network / reachability probe
python3 installer/bimmhacks_installer.py bridge-uninstall --key <id_rsa>           # remove the bridge helper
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
