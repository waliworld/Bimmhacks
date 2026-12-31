# Upstream sources

This project bundles three upstream repositories, each copied unchanged except where noted.

## 1. `idrive7-apps/` — the custom apps

- **Repository:** https://github.com/cauliflowermossgrape/idrive7-apps
- **Commit:** `8213223b039a3757e3559e08913140148a1f753b` (2026-11-08, "Merge PR #110: Redline 1.15.0 ...")
- **Licence:** MIT (`idrive7-apps/LICENSE`); Doom app GPL-2.0 (`idrive7-apps/apps/doom/LICENSE`,
  source in `idrive7-apps/third_party/doomgeneric`); fonts SIL OFL 1.1.
- **Change:** `kit/tools/make_kit.py` honours `MGU_NO_DOCKER=1` (set by the installer) to skip the
  Docker build of the GPU renderer and ship the committed prebuilt one, and under it never asks
  "Continue anyway? [y/N]" (`ask()`; upstream's own `prebuilt/SOURCE_SHA256` is older than its source,
  so the question comes up for everyone without Docker). Without that, a Windows PC died with an
  `EOFError` there: it passes the NUL device off as a terminal, so `isatty()` said "ask" and nobody
  could answer. The installer also starts such tools with a closed pipe for stdin instead of NUL.

## 2. `tools/idrive7-8-ssh-root/` — root access over ENET

- **Repository:** https://github.com/cauliflowermossgrape/idrive7-8-ssh-root
- **Commit:** `25ec75ac59e1ca07b81ee07f5030afb26c8bb887` (2026, upstream `main` HEAD). Previously
  `6d4928e` (which, with the `e1d0bdd` guard cherry-picked on top, was the prior vendored base). The
  base `6d4928e` had already brought: `mgu7/preflight.py` (a read-only coding backup before flashing —
  scans the coding store 0x3000-0x3FFF + identification over ENET, reads twice and verifies, writes
  `coding_MGU.txt` + a `RESTORE.txt` that steers restore to VO / code-by-FA re-coding, issue #10),
  the `enter-prog` / `exit-prog` recovery commands (`mgu7/diag.exit_programming`,
  `flash.run(stop_after=)`) for a unit stuck on the blue programming screen, and the removal of the
  interactive y/n prompts (the tool is driven non-interactively here).
- **This re-sync (`6d4928e` → `25ec75a`)** brings four upstream commits:
  - `e1d0bdd` — flash stops at frame 17 when the HU refuses programming mode (already cherry-picked into
    the prior base; now pulled in cleanly, `mgu7/flash.py` + `tests/test_flash_prog_abort.py` unchanged).
  - `ed80194`, `b81ee6b` — README-only (B&W/surround audio faults after flashing, issue #73; recommend
    E-Sys over BimmerCode for coding backup/restore).
  - `25ec75a` — **ENET discovery fix (issue #99)** + a GUI window-overflow fix (#106). The discovery fix
    is the one that matters here: `mgu7/discovery.py` read each Windows adapter address **little-endian**
    (`struct.unpack_from('<I', ...)`), reversing the octets so per-adapter directed broadcasts went out
    as garbage (e.g. `192.168.0.43/24` → `43.0.168.255`) and only the hardcoded link-local fallback ever
    reached the car. Now read big-endian (`'>I'`), loopback excluded, with `no_gateway_hint()` /
    `interface_ipv4s()` wired into `ssh_enable.py` for a targeted "no ENET gateway responded" diagnostic,
    and a new `tests/test_discovery.py`. This reaches our users because the installer runs the root step
    with `gateway='auto'` (no `--gateway`), so the tool self-discovers. The GUI redesign/overflow fix is
    vendored but unused — the Bimmhacks installer is the front end.
- **Licence:** The Unlicense (public domain) — `tools/idrive7-8-ssh-root/LICENSE`.
- The base copy excludes `build/`, `dist/`, `data/enrollments/`, `data/logs/` and caches. The
  shared flash assets in `data/assets/` are kept (the tool needs them). Per-car SSH keys the tool
  writes to `data/enrollments/<VIN>/` are never committed or shipped.
- The installer calls its `ssh_enable.py` as a subprocess; it needs the `cryptography` Python
  package, which the installer installs on demand (`pip install --user cryptography`).
- `installer/coding_backup.py` holds our coding backup/restore engine and adds a **separate, independent**
  `preflight` command (`preflight_backup()`, reusing `mgu7.preflight.backup`). The two are not coupled:
  "Back up coding" writes the real `.ncd` + manifest, "Read-only backup" writes only the preflight record.
  The vendored `tools/idrive7-8-ssh-root/tests/test_preflight.py` validates preflight in CI.

## 3. `tools/mgu-store/` — the on-car App Store

- **Repository (canonical):** https://github.com/robertnisipeanu/mgu-store
  (mirrored at https://github.com/cauliflowermossgrape/mgu-store, from which this copy was taken)
- **Commit:** `648c7874b40c51375e6647f936f85ae501498bd1`
- **Licence:** GPL-3.0-or-later — `tools/mgu-store/LICENSE`, notices in `THIRD_PARTY_NOTICES.md`.
- Only the single-file installer `deploy/mgu-install.js` is vendored (plus its licence and
  `sources.json`). It is a self-contained Node 18+ script with no dependencies; the installer runs
  it as `node mgu-install.js first-install …`, and it downloads the Store's components from the
  mgu-store GitHub releases at install time. The vendored file keeps its GPL header and is invoked
  as a separate process (arm's-length aggregation), not linked into the Python installer.
- **Local patches (base-unit coding support):** two small, GPL-licensed changes, marked in the file so
  they can be re-applied if the vendored file is updated:
  1. A `--force-coding` option on `first-install` (arg parser + the `checkCoding` gate in `firstInstall`,
     and the usage header). Upstream aborts the install (exit 2) whenever the on-unit coding check reports
     `default`/`invalid`; that check reads `/dev/shm/rawcodingdata` byte `0x28` with offsets derived from
     the newer verified units, so an older/base MGU with valid restored coding can be misread and refused.
     `--force-coding` lets the install proceed anyway.
  2. `CODING_CHECK`'s "is the app manager running?" escape hatch was broadened from a hard-coded list of
     MainApp paths (`oap-mainapp/src/main.js`, `oap-mainapp21/...`) to any node process whose cmdline
     contains `oap-mainapp` and `/src/main` and ends `.js`, so a base unit whose MainApp lives under a
     different `oap_<uid>` dir is still recognised and the check prints `ok` instead of falsely refusing.

## 4. idrive-apps (robertnisipeanu/idrive-apps) — not vendored

- **Repository:** https://github.com/robertnisipeanu/idrive-apps (GPL-3.0)
- Not copied into this repo: it is a built-in **mgu-store** source and is installed through the
  on-car Store (online) or staged to USB with `mgu-install.js usb-repo github:robertnisipeanu/idrive-apps`
  (offline). The installer points the on-car Store at it (built-in source, or `install-idrive-apps` /
  `usb-repo`), so nothing from the repo needs to ship in the client package.

## 5. car-apps (IterioDev/car-apps) — not vendored

- **Repository:** https://github.com/IterioDev/car-apps (**PolyForm Strict 1.0.0** — NOT open
  source; do not copy or redistribute it). It is a built-in **mgu-store** source, installed through
  the on-car Store or staged to USB at the car owner's choice. Nothing from it is copied into this
  repository; the installer only points the Store at it.

## 6. `tools/beem-flash/` — the BeeM-Flash wireless bridge helper

- **Repository:** https://github.com/waliworld/BeeM-Flash
- **Commit:** `30ef59e` (v2.31.0 — reads the car's firewall correctly; `--open-iface wifi`). Was
  `3ce950d` (v2.30.0), `bc83a1e` (v2.29.0), `7f8bc99` (v2.28.0) and `3d09482`.
- **Licence:** MIT (TunedByWali) — `tools/beem-flash/LICENSE`, with `NOTICE.md`.
- Only the bridge tooling is vendored, not the full BeeM-Flash app: `beem-bridge/` (the root daemon
  `beem-bridged.js`, its systemd unit, `install.sh` / `uninstall.sh`, `INSTALL.md`, `README.md`),
  `beem-probe/` and `bridge-probes/probe-car.sh` (read-only on-car probes), and `docs/BRIDGE.md`. The
  installer's **Wireless Bridge** tab streams these to a rooted unit over SSH and runs them (`do_beem`):
  `--probe` (capability), install (with `--app-uid` / `--open-iface` / `--channel` / `--take-iface` /
  `--no-systemd`), `--status`, uninstall, and the car probe. install.sh options are validated before they
  reach the remote shell (`_beem_install_args`).
- **The `setsid` bug is fixed upstream (v2.29.0), so we carry no local patch.** We found it from a real
  car (2023 X3, read-only `/etc`): `install.sh`'s detached fallback called `setsid` unconditionally, the
  unit's busybox had none, so the helper never started while a pid was still recorded and the install only
  said "is NOT answering". Upstream now starts in three tiers — a boot service in `/etc/systemd/system`
  (only when `/etc` is writable), else a **`systemd-run` transient unit** (supervised, `Restart=always`,
  no write to `/etc`, but gone after a restart), else `nohup` / plain background — and it reports a
  `boot:` line saying whether it will come back. Two other gaps we flagged are fixed in the same release:
  `--status` now tries **every** socket path (a daemon that could only create `/dev/shm` used to look
  dead), and the daemon **ignores `SIGHUP`** so a background start survives the SSH session. The probe
  also now reads the iptables/nft INPUT policy, which is what decides whether `--open-iface` is needed.
- **v2.30.0 matters for MGU head units:** they filter inbound traffic with **nftables** (table `ip
  filter`, chain `input`) and the Wi-Fi interface is an **allow-list** (CarPlay 7000, Android Auto 7612,
  ...). Before v2.30 `--open-iface` only knew iptables and simply noted "nftables in use - not modified",
  so on such a unit it opened **nothing**. It now inserts rules at the top of the input chain, tagged with
  the comment `beem-bridge`, removes them again by handle, and calls `nft` through `execFileSync` (no
  shell, so no value is shell-interpreted). The probe now prints a per-interface verdict for the bridge
  ports (OPEN / BLOCKED by <rule> / accepted) and the full input chain.
- **v2.31.0 fixes a false "accepted" verdict we hit on the car.** v2.30's `fwVerdict()` looked for a
  catch-all drop but threw away any line matching `/dport|sport|saddr|daddr|limit|flags/` — and the real
  catch-all on an MGU is `log prefix "Blocking unknown connection: " flags skuid drop`, where `flags` is a
  *log* option, not a packet match. So a chain with `policy accept` ending in `jump logblocked` read as
  open when it is closed. v2.31 walks the rules in order instead (evaluating `jump` inline and returning
  from it, not returning from `goto`), strips comments and `log prefix` before matching, and reports a
  verdict per bridge port. It also adds `--open-iface wifi` (the nft pattern `wl*`, so the car's own Wi-Fi
  **and** a hotspot it joined) and a post-install `--fw-check` that says outright when the ports are
  dropped. Our installer fills the field with `wifi` and surfaces that check.
- The bridge is **OFF by default**: the helper never talks to the car (the app does, every request
  approved on the car's screen), and it broadcasts nothing until the owner turns on WI-FI: OWN from the
  app. The installer only deploys the helper and runs its probes. Everything here is for the owner's own
  vehicle. The Wireless Bridge tab is also gated by an access code during testing (see below).
  `installer/tests/test_bridge.py` proves the deploy copies the right files, validates the options, and
  that the read-only actions run no destructive command.

## Bimmhacks additions (not upstream)

- `installer/coding_backup.py` is the coding engine: over ENET/DoIP (reusing the vendored `mgu7` package)
  it takes a snapshot (CAFD versions / VIN / IP / faults) and, where the unit hands it over, backs up the
  coding data as a real **`.ncd`** (Motorola S-record, `installer/srec.py` — byte-identical to a
  BimmerUtility backup), then can **verify** and **restore** it. The protocol is the VERIFIED HU_MGU one
  (read `22 30xx`, write `2E 30xx`, SecurityAccess, finalise/short-VIN/reset/clear). Restore is
  safe-by-construction: it writes only the DIDs it read, gates on a VIN match (a wiped/default CAFD -
  `FFFFFFFF`, the post-flash state - is expected and allowed; a different real CAFD is still refused), and
  requires a typed confirmation. The SecurityAccess response (`27 02`) is a ~132-byte cryptographic signature
  over the 8-byte seed (`00 00 00 20` + 128 bytes) from BMW's signing credential — not a pasteable key, and
  not a transform recoverable from captured seed→key pairs. So the installer holds no credential and
  **delegates** each seed to a signer the operator configures in `installer/mgu-coding-signer.json`
  (`installer/mgu_coding_signer.py`: a `command` subprocess signer or an `http` signing service; the
  credential lives with the signer, never in the repo, and the config file is gitignored). With a signer
  configured, restore/One-click write with no Autel; without one the write stops safely at SecurityAccess and
  the `.ncd` is restored with Autel / E-Sys — the car's own NRC on a bad signature is the final guard. Tests:
  `test_coding_signer.py` (the signer slot: no-signer/unavailable, a command signer used, end-to-end restore
  delegating to the signer), `test_coding_restore.py` (round-trip with a test signer, the gates, a no-signer
  write writes nothing) and `test_coding_backup.py` (the `.ncd` parses back to the DIDs read).
- `installer/coding_external.py` is the **full handoff**: instead of the signer-plus-`0x2E` write, the
  operator's own coding tool (Autel / E-Sys / a vendored CLI / a service) does the whole backup and/or
  restore, and one-click auto-invokes it (a `command` subprocess or an `http` call) and waits. Configured
  in `installer/mgu-coding-tool.json` (gitignored); the reference stub is `installer/external/mgu-code-tool`.
  One-click chooses per car with a cascade — **external tool → coding signer → saved `.ncd` + Autel** for
  the restore, and the external tool is a fallback for backup when the keyless `0x22` read gets
  versions-only. No credential lives in the installer either way. Tests: `test_coding_external.py` (the
  adapter: backup writes the asked-for `.ncd`, restore is invoked with it, `success_regex` + non-zero exit,
  and the one-click restore cascade picks external over signer over manual).
- `idrive7-apps/apps/bimmhacks_hello/` is a small original example app (MIT, part of this project)
  that builds with the idrive7-apps kit; it is the starter for `docs/MAKE-YOUR-OWN-APP.md`.
- `idrive7-apps/apps/bimmhacks_tuner/` is an original app (MIT, part of this project): gauges, CSV
  datalogger, engine-unit fault read/clear and an off-by-default map switch for a car that already
  runs a multi-map tune. It reuses, with attribution, M Vitals' engine-unit identifier lists
  (`config.dme`) and Engine Config's two map-switch commands (captured by a1-mapping, PR #23 of
  idrive7-apps). Tests: `idrive7-apps/kit/tools/test_bimmhacks_tuner.js`. It does not flash.
- `installer/pid_capture.py` reads a Wireshark capture (pcap / pcapng) of the ENET link, or a root-tool
  session log, and reports which diagnostic identifiers a logging tool asked the car for, writing a
  `custom_pids.json` skeleton for Bimmhacks Tuner. Offline; it never talks to the car.
- The installer adds a **head-unit arch guard** around the vendored root tool: the GUI "Head unit" box
  starts blank (no id7 default) and a **Detect head unit** button reads the unit's BTLD software level over
  ENET (036.xxx = iDrive 8, 030.xxx and older = iDrive 7) to set it. Before any flash, `assert_arch_matches`
  re-reads that level and **refuses a family mismatch** (e.g. id7 selected on an id8 unit), which upstream
  does not check - flashing the wrong image partially writes the wrong regions and leaves the unit stuck on
  the blue programming screen. The CLI `root-flash` / `root-fix-key` now require an explicit `--arch`. Tests:
  `installer/tests/test_guards.py` (ArchDetection + the mismatch/missing-arch guards).
- `tools/mgu-check/mgu-check.js` is a first-party, read-only on-car diagnostic (from the MGU Styles
  tooling, part of this project — not third-party): run over SSH it reports on MGU Styles, the phone map
  on the cluster (Maps on cluster) and the cluster renderer, for the first drives of a release. It only
  reads the unit (files + the renderer's status socket as a client that draws nothing), writes nothing,
  and always exits 0 with a report (2 on a bad argument). The installer stages and runs it via
  `do_mgu_check` (App Store tab button and the `mgu-check` CLI action); paths can be overridden with the
  env vars `MGU_CHECK_SOCK` / `MGU_CHECK_WAZE` / `MGU_CHECK_OAP` / `MGU_CHECK_TOOLS`. Tests:
  `installer/tests/test_mgu_check.py`.
- `installer/tests/` holds a fake ENET gateway (`fake_enet.py`, which also answers the root tool's
  enrollment routines) and a fake `ssh` (`fake_ssh.sh`), with tests that drive the real coding-snapshot,
  VIN-detection and root-tool `status` code against them (`test_coding_backup.py`), the installer's safety
  guards — a refused flash must send the car nothing (`test_guards.py`) —, the root-access *enable* path end
  to end through the real tool and through the installer (`test_root_enable.py`), and the capture analyser
  on synthetic pcap/pcapng files (`test_pid_capture.py`).
- `installer/unit_add_source.js` is an original script the installer sends to the head unit over ssh
  (`node -`, the unit's own Node 8): it asks the Store's updater to add a GitHub repo as a Store source
  with the `source-add` request every Store client uses (mgu-store `native/mgu-updater/README.md`, "The
  socket"), with the secret the updater leaves for the Store. It is how RideTube and a repo of your own
  get into the Store. `installer/tests/test_store_updater.py` runs it against the **real** mgu-updater
  from a checkout of mgu-store pinned in `installer/tests/MGU_STORE_COMMIT` (`updater_harness.js` starts
  it on a throw-away layout; nothing is vendored or shipped).
- `installer/screenshots/` holds screenshots of the window's six tabs (plus an overview), made by
  `installer/tests/desktop_shots.py`, which opens the real window under Xvfb and captures each tab
  (developer tool; not shipped).
- `installer/pocket_server.py` + `installer/pocket/` is **Bimmhacks Pocket**: the same installer
  functions behind a small HTTP/JSON server and a phone-sized page, for a box (a Raspberry Pi) on
  the ENET cable; `setup-box.sh` turns a Pi into that box. It can stage the Store package on the box
  (`usb-repo` + `first-install --from`) so the App Store installs with no internet on the box.
  Tests: `installer/tests/test_pocket.py` (the gates, the read-only actions, the snapshot download
  and the root ENABLE path through the server, all against the fake car).
- `installer/bimmhacks_installer.py` is the window + CLI that drives all of the above. The flashing
  app, installer and Bimmhacks apps were developed by **Mr. Wali**.

## References reviewed for native HU_MGU coding recovery

- **BeeEmUu** has BMW diagnostics on E, F, and G series and a simulator. Its published feature status
  keeps vehicle coding and flashing outside the plugin write capabilities. GPL-3.0-or-later.
  [Feature status](https://github.com/ohgeeceee/beemuu/blob/main/docs/feature-status.md)
- **BMW_HU_Info** lists MGU among its supported head units, while the NCD read/write demonstration
  names Evo and Enav. The public tree at `c140b1d` contains a README alone, so the MGU coding workflow
  cannot be verified from this repository. [Public tree](https://github.com/Viaszx/BMW_HU_Info/tree/c140b1d62ca59e0043a8c620eb390c96e6272c76)
- **BimmerDaten** edits NCS Expert `.trc` files and exports `.MAN`. It works with BMW Standard Tools,
  including a WinKFP helper. Its documented scope does not include HU_MGU CAFD or NCD recovery.
  GPL-3.0. [Project documentation](https://github.com/zer02dev/BimmerDaten)
- **BimmerUtility RemoteUtility** provides a free client for reading and writing backup files. Its
  published workflow uses BimmerUtility's Backup Editor for CAFD injection and vehicle-order coding.
  The vendor page documents the application workflow. It gives no embeddable SDK or confirmation
  of support for Bimmhacks' raw NCD files and wiped HU_MGU CAFDs. [RemoteUtility](https://www.bimmerutility.com/remoteutility)

These references document diagnostics and product workflows. A native integration still needs a
documented, authorized HU_MGU write component and confirmation of wiped CAFD recovery on supported units.

## Updating to newer upstream versions

```sh
# apps
git clone --depth 1 https://github.com/cauliflowermossgrape/idrive7-apps /tmp/apps
rm -rf idrive7-apps && mkdir idrive7-apps
(cd /tmp/apps && tar cf - --exclude=./.git .) | tar xf - -C idrive7-apps
# re-apply the MGU_NO_DOCKER lines in idrive7-apps/kit/tools/make_kit.py (pick_renderer, and ask(): no prompt under it)

# root tool
git clone --depth 1 https://github.com/cauliflowermossgrape/idrive7-8-ssh-root /tmp/sshroot
rm -rf tools/idrive7-8-ssh-root && mkdir tools/idrive7-8-ssh-root
(cd /tmp/sshroot && tar cf - --exclude=./.git --exclude=./build --exclude=./dist \
   --exclude='./data/enrollments' --exclude='./data/logs' .) | tar xf - -C tools/idrive7-8-ssh-root

# store installer
git clone --depth 1 https://github.com/cauliflowermossgrape/mgu-store /tmp/store
cp /tmp/store/deploy/mgu-install.js /tmp/store/LICENSE /tmp/store/THIRD_PARTY_NOTICES.md \
   /tmp/store/deploy/sources.json tools/mgu-store/

# then update the commit hashes above and bump VERSION in installer/bimmhacks_installer.py
python3 installer/make_client_package.py          # builds two zips: PC installer + Pocket box
```

`make_client_package.py` builds **two independent zips** so the PC and Pocket releases are separate:
`Bimmhacks-MGU-Installer-<version>.zip` (the desktop app, with no Pocket code) and
`Bimmhacks-Pocket-<version>.zip` (the box: the Pocket server, its page and the engine it drives). Pass
`--pc` or `--pocket` to build just one. Neither ships the `idrive7-apps` tree (apps install from the
on-car Store), the tests, screenshots, or client keys.

Not included (and never to be committed or shipped): BMW's `oap-sdk` and any built `.mgu`. They
contain BMW's copyrighted code.
