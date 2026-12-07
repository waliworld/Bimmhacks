# Bimmhacks MGU: Client Guide (iDrive 7 & 8)

Three things, in order, on BMWs with the **MGU head unit (iDrive 7 & 8)**:

1. **Root access** over an ENET cable (one flash per car), with a **coding backup** taken first.
2. **Coding backup & restore** — the backup is a real `.ncd` (the actual coding bytes, read with no key);
   the flash wipes the coding, and restore writes it back over the verified protocol. The write's
   SecurityAccess is a **signature over the seed**, so it is delegated to a **coding signer** you run
   (`installer/mgu-coding-signer.json` — your signing service, or a local signer). With a signer configured,
   One-click restores with **no Autel**; without one you restore the `.ncd` with Autel / E-Sys. The installer
   never holds a BMW credential.
3. An **on-car App Store** — once it is installed, you browse, install and update every app from the
   car's own screen (RideTube, cluster/HUD maps, IterioDev's car-apps, and your own repo).

Apps are **not** built on the PC any more: they come from the on-car Store. The installer window has
tabs — **One-click → Root access → App Store → Wireless Bridge → Credits.** **One-click**
does the whole job from one screen (see below); the other tabs are the same steps one button at a time.
(Wireless Bridge is experimental; most cars only need One-click, or Root access + App Store.) The **Car** panel at the
top (VIN, head unit, root SSH key, IP address) is shared, and the **Activity** log at the bottom shows
what every button did.

> Flashing app and installer developed by **Mr. Wali**. Root tool and Store are open source — see the
> **Credits** tab.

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

The first tab does the whole job and keeps every backup in one list.

1. **Wired ENET cable, ignition on, battery charger on.**
2. **Identify car (read-only).** One read fills the **VIN** and the **Head unit** box. iDrive 8 is set to
   **id8-bdc3** (M2 / M3 / M4 / X3M / X4M); for an **X7 LCI, XM or a U-chassis** car change it to **id8-bcp**
   — the variant can't be read from the car.
3. Tick the steps (all on by default): **Back up coding** (always, first) · **Flash + enable SSH** (untick if
   the car is already rooted) · **Restore coding** (writes the `.ncd` back) · **Install the App Store**.
4. **Run all**, read the summary dialog, confirm. It runs in order and **stops at the first problem**. With
   a coding signer configured the summary reads:
   ```
   DONE    Back up coding - coding data captured
   DONE    Flash + enable SSH - root SSH on at 169.254.26.51
   DONE    Restore coding - coding written back (no Autel)
   DONE    Install App Store - open Apps > Store on the car
   ```
   Nothing after a *failed* step runs. Fix that step on its own tab, then re-run with the done steps unticked.
5. **The flash wipes the coding, and the signer puts it back.** With a coding signer configured
   (`installer/mgu-coding-signer.json`), One-click writes the coding back itself — **no Autel**. If no signer
   is configured yet, the restore step becomes a **TO DO**: your coding is saved as a real `.ncd`, so restore
   it with **Autel / E-Sys / BimmerUtility** (then power-cycle) before the Store check is happy.

**Backups (right-hand card).** Every coding backup this tool has taken, for every car, newest first.
**Data** `full` = coding captured as a **real `.ncd`**; `info` = versions only (re-code by FA). Pick one →
**Verify** (compare with the car, read-only) · **Dry run** (writes nothing) · **Restore (needs signer)** — it
refuses a backup from a different VIN, but a wiped/default CAFD (the state right after a flash) is expected
and allowed — that is exactly when you restore. With a coding signer configured the write runs with no Autel;
without it, it stops safely and you restore the `.ncd` with Autel / E-Sys. **Open folder** shows the files
(`coding-backups/`), including the E-Sys / Autel-ready `.ncd` files.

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

A **flash** wipes the coding, and your backup's `.ncd` is the copy you put back. If a **coding signer** is
configured (`installer/mgu-coding-signer.json`), the tool writes it back itself over the verified protocol —
**no Autel**. If not, the reliable manual path is to code **HU_MGU by FA (vehicle order / VO coding)** in
E-Sys / BimmerCode.

> **Why not just import the `.ncd`?** A flash wipes the **CAFD identifier** to `FFFFFFFF`. A raw `.ncd`
> import (Autel / E-Sys / BimmerUtility) matches the file's CAFD to the one **on the unit** — with it wiped
> there is nothing to map onto, so the import won't apply and you'll be forced to code by FA anyway. The
> saved `.ncd` is still the exact record of your pre-flash coding (use it to **Verify**, or once the CAFD is
> back). The dependable routes on a freshly-flashed unit are the **coding signer** (writes it over the wire)
> or **code-by-FA** (rebuilds the CAFD, then codes).
>
> **Values vs. the CAFD — what the signer does.** The CAFD identifier lives in the unit's **SVK**, a region
> *separate* from the coding data the write touches. The signer write restores the coding **values**; whether
> it also re-registers the **CAFD** depends on the unit. So after a signer restore the tool **reads the SVK
> back** and reports it: if the CAFD is re-established, you're **fully coded, no Autel, no FA**; if the values
> wrote but the CAFD still reads `FFFFFFFF`, the tool **says so and holds the App Store**, and you set the CAFD
> by **code-by-FA** (or an external tool that does the FA/SVT step — which is what an Autel restore does). An
> Autel backup→restore worked for you precisely because the Autel re-registers the CAFD as part of its restore.

- **Verify coding** — read-only. Reads the car and compares each coding DID to the backup. Writes nothing.
- **Dry run** — shows what a restore *would* write, DID by DID. Writes nothing, needs no signer.
- **Restore coding (needs signer)** — runs the verified write sequence back to the car. It checks the **VIN**
  and refuses a different unit; a **wiped/default CAFD** (what a flash leaves — `FFFFFFFF`) is **expected and
  allowed**, because that is exactly when you restore. It **writes only the exact DIDs it read**. With a
  coding signer configured it completes with no Autel; without it, it **stops safely having written nothing** at
  SecurityAccess, and you restore the `.ncd` with Autel / E-Sys. After the write it **re-reads the SVK** and
  tells you whether the **CAFD** actually came back — if only the values wrote, it says to set the CAFD by FA.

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
> **Setup:** copy `installer/mgu-coding-signer.sample.json` to `installer/mgu-coding-signer.json`, point it
> at `installer/signer/mgu-sign`, and wire your real signer into that stub's `sign()`. Full steps and the
> contract are in **`installer/signer/README.md`**. The stub ships with a placeholder that a real car safely
> rejects until you wire your credential in — so you can test the whole pipeline first.
>
> **Or a full handoff.** Instead of the signer, you can point the installer at your own coding tool
> (`installer/mgu-coding-tool.json`) and it will auto-invoke that tool to do the whole backup / restore.
> One-click picks per car: **external tool → coding signer → saved `.ncd` + Autel**. See
> **`installer/external/README.md`**.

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

## Wireless Bridge (experimental — your own car)

The **Wireless Bridge** tab deploys the [BeeM-Flash](https://github.com/waliworld/BeeM-Flash) wireless
bridge: a small root helper on the head unit so a phone or a tool like **xHP** can reach the car *through*
the MGU over Wi-Fi — no ENET cable or paid Wi-Fi-ENET adapter. Root access must be done first (it needs
the car SSH key).

> **Access code (testing).** While the bridge is in testing this tab is **locked**: open it by entering
> the access code the owner gave you, then **Unlock**. Only invited testers get the code; it stays this
> way until testing is done. (Owners: change the shared code with
> `python3 installer/bimmhacks_installer.py bridge-set-code`, then rebuild the package.)

> This is experimental and for a car you own. The installer only **deploys the helper and runs probes** —
> it never turns the bridge on. The helper never talks to the car (the app does, and every request is
> approved on the car's screen), and the bridge stays **off by default**: you turn it on from the app.

Steps:

1. **Check unit (AP probe)** — read-only. Reports what this head unit can do (Wi-Fi AP mode, `hostapd`,
   channel). Changes nothing. If something reads NO / MISSING, see the **Install guide** button (§8).
2. Set **App uid** — on the car, **BeeM-Flash → SETUP → DIAG**, line **P8** shows `uid NNNNN`. Type it in
   (the default **12261** is right for most cars).
3. **Install bridge helper** — copies the helper to the unit and installs it as a root service that starts
   at boot, then checks it answers. *Advanced* (only if a probe tells you to): **Take over Wi-Fi radio**
   (the car's own Wi-Fi / CarPlay drop while the bridge network is on), **open car-Wi-Fi iface**, and a
   fixed **channel**.
4. On the car: **BeeM-Flash → CONNECT → WIRELESS BRIDGE → BRIDGE: ON**, then tap **WI-FI: CAR** so it reads
   **WI-FI: OWN**. The screen shows a network name, password and the tool address (`192.168.44.1`, ports
   `13400` / `6801`). Join it from the phone and point your tool there.
5. **Status** — asks the running helper for its live state (network, devices, errors).
6. **Bridge log** — read-only. Shows the helper's own log, whether its process is alive, which control
   sockets exist and whether `/run` is writable. **This is what to press when an install says the helper
   "is NOT answering".**
7. **Remove bridge helper** — stops the service and removes it; the network goes down. The car's own Wi-Fi
   is untouched.

> **If the probe says `hostapd: MISSING` or `iw: MISSING`** (or AP mode NO), this head unit **cannot host
> its own Wi-Fi network** — "WI-FI: OWN" will not come up on it, no matter what. The bridge still works on
> a network the car is **already** on: install with the **open car-Wi-Fi iface** field set to the car's
> Wi-Fi interface (usually `wlan_bridge`), then join that network from the phone and use the address the
> car shows; or join the car to your phone's hotspot instead.

> **If the car probe is never reached in EITHER phase**, the wireless path itself is the problem, not the
> firewall (phase B holds an accept rule open while you retry). Both the car's own Wi-Fi and a phone
> hotspot commonly **isolate their clients**, so nothing can reach the head unit on them. What works is an
> **ordinary Wi-Fi router / travel router with client (AP) isolation turned off**: join the car to it, put
> the tool on the same network, and use the car's address on that interface. Also make sure the phone
> actually stayed on that Wi-Fi — iOS falls back to cellular when it reports "No Internet Connection".

> **If a tool still cannot connect, check what is listening.** The helper only handles the Wi-Fi and the
> firewall — the **listener is the BeeM-Flash app on the car**. The car probe's *P2b* section says which
> ports are up. `tcp 6801` is HSFZ/ENET, the port **MHD, E-Sys and ISTA** use; if it reads *NOT listening*
> while 13400 (DoIP) is up, update the **app on the car** (Apps → Store) to **v2.30.0 or newer** and turn
> **BRIDGE: ON**. No amount of firewall opening fixes a missing listener.

> **Fill in "open car-Wi-Fi iface".** On a unit that cannot host its own AP this is the whole point of the
> helper — installing with it empty opens nothing. Run **Check unit (AP probe)** first: it now fills the
> field in for you with **`wifi`** — every Wi-Fi interface, i.e. the car's own Wi-Fi *and* a hotspot it joined — then install again. From BeeM-Flash v2.31 the install also checks the car's firewall and says outright if the bridge ports are being dropped.

> **If `/etc` is read-only** the boot service cannot be written. The helper still starts — as a
> *transient* supervised service where the unit has `systemd-run`, otherwise in the background — and the
> install prints a **`boot:`** line telling you which. In that case it does **not** come back after a
> head-unit restart: re-run the install after one.

The **Install guide** button opens the full step-by-step (`tools/beem-flash/beem-bridge/INSTALL.md`), and
**Bridge design & status** opens the design notes. **Developer probes → Car probe** is read-only: it maps
the unit's network and tests whether a phone on the hotspot can reach a listener on the head unit.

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
