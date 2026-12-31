# Bimmhacks — build & maintenance handoff

**Scope:** the Bimmhacks **desktop app + Pocket box** (the PC/box product). The iPhone work is not
covered here: there is a **read-only** `ios/` Pocket app in this same repo (its own doc is
`POCKET-HANDOFF.md`), and the **full standalone** iPhone port (root/flash/store on-device) lives in the
separate repo `waliworld/beemhacksios`.

**Repo:** `waliworld/Bimmhacks` · **dev branch:** `claude/friendly-mccarthy-mq2sgj` (branch here; push
only here without explicit permission) · **current `VERSION`:** `1.33.0`
(`installer/bimmhacks_installer.py:38`).

---

## 1. What Bimmhacks is

A toolkit that roots and customizes BMW **iDrive 7 & 8** head units (HU_MGU) over the car's **ENET**
(Ethernet-over-OBD) link. As of **v1.33.0** it brings these into one window:

1. **Root access** — enable SSH on the head unit (flash a small payload over ENET/HSFZ). A unit stuck on
   the blue programming screen is recovered with **Fix blue screen** (the root tool's `exit-prog`, no
   flash). A flash **wipes coding**, so flash-and-enable-SSH forces a coding backup first.
2. **Coding backup & restore** — read the car's coding (NCD) to a real `.ncd` S-record, and write it
   back (experimental, vehicle-authorized), with a signed `27 02` security-access credential. Verify and
   Dry run are read-only.
3. **On-car App Store** — install the MGU App Store so the owner can add apps/styles from the car.
4. **Styles / sources** — add app repositories (RideTube, iDrive-apps maps, custom repos) to the Store.
5. **OBD Reports** (v1.33.0) — an offline report viewer that compares TXT/JSON fault scans from the same
   VIN and module (`CLIENT-GUIDE.md#obd-reports`). It holds no coding data.
6. **DME Services** (v1.33.0) — informational BMW-service / programming-coverage guidance
   (`docs/DME-SERVICES.md`). **No DME unlock or new native coding write is included** — a deliberate line
   Bimmhacks does not cross.

It ships to clients two ways, both built from this one repo:
- **PC installer** (`Bimmhacks-MGU-Installer-<version>.zip`) — a cross-platform Tkinter GUI + CLI the
  client runs on their Windows/macOS/Linux PC, connected to the car by an ENET cable.
- **Pocket box** (`Bimmhacks-Pocket-<version>.zip`) — a Raspberry Pi running `pocket_server.py`, driven
  from the client's phone browser (`installer/pocket/index.html`); for clients with no PC.

---

## 2. Repository layout

| Path | What it is |
|---|---|
| `installer/bimmhacks_installer.py` | **The desktop app.** Tkinter GUI + full CLI. ~2600 lines. The orchestrator for every stage. |
| `installer/coding_backup.py` + `installer/srec.py` | Coding backup/restore engine (HSFZ `0x22` read → NCD S-record; `27 02`+`2E`+`31 01 0F01` finalize; SVK/CAFD read-back). |
| `installer/coding_external.py` | Adapter to drive an external coding tool (E-Sys/BimmerCode-style) as a fallback cascade. |
| `installer/mgu_coding_signer.py` + `installer/signer/` | The `27 02` RSA signer. `signer/mgu-sign`, `signer/bench_key.py` (the `# <-- SWAP` seam between the bench key and the real key). |
| `installer/pocket_server.py` + `installer/pocket/` | Pocket box: HTTP server + phone web UI. Same action set as the CLI. |
| `installer/make_client_package.py` | Builds the two client zips into `dist/`. |
| `installer/make_store_sources_pdf.py` | Regenerates `docs/Store-Sources.pdf`. |
| `installer/tests/` | The test suite (fake-car harness; see §7). |
| `tools/idrive7-8-ssh-root/` | **Vendored upstream** — the root-over-ENET tool. Driven by the installer via `ssh_enable.py`. |
| `tools/mgu-store/` | **Vendored upstream** — the on-car App Store installer (`mgu-install.js`, Node). |
| `idrive7-apps/` | **Vendored upstream** — app build kit (`kit/tools/make_kit.py`). Store content, not shipped in the PC zip. |
| `UPSTREAM.md` | **Read this before touching anything under `tools/` or `idrive7-apps/`.** Records every vendored commit, the local patches, and the exact re-sync recipe. |
| `README.md` | User + maintainer guide. |
| `CLIENT-GUIDE.md` | Client-facing instructions (incl. `#obd-reports`). |
| `docs/DME-SERVICES.md` | BMW-service / programming-coverage guidance behind the DME Services view. |
| `ios/` | **Read-only** SwiftUI Pocket app (iPhone/iPad, v0.2.1) — reads VIN + faults, exports a JSON report for OBD Reports. Cannot root/flash/code. Its own doc is `POCKET-HANDOFF.md`. (The full standalone port is the separate `beemhacksios` repo.) |
| `POCKET-HANDOFF.md` | Developer handoff for the read-only `ios/` Pocket app. |
| `beta/` | Prior packaged beta(s), e.g. `v1.29.0`. |
| `.github/workflows/client-package.yml` | CI: desktop/box test suite + builds the zips on every push. |
| `.github/workflows/` (Pocket iPhone) | CI for the read-only `ios/` app (builds the unsigned IPA). |

---

## 3. The desktop app: stages

`bimmhacks_installer.py` runs the car work as ordered stages, each a CLI subcommand and a GUI button;
"one-click" chains them with the correct gates:

- **Stage A — root access** (`root-status` / `root-flash` / `root-enable` / `root-fix-key` /
  `root-disable` / `root-exit-prog`). Shells out to the vendored `tools/idrive7-8-ssh-root/ssh_enable.py`
  as a subprocess (the helper around line ~316 of the installer). `root-flash` **refuses without `--confirm-backup`**. ENET
  gateway is auto-discovered by the tool unless `--gateway` is passed (default `auto`).
- **Stage B — coding backup/restore** (`backup-coding` / `preflight-coding` / `verify-coding` /
  `restore-coding`). Restore is **experimental** and gated behind `--confirm-restore`; it re-reads SVK
  and confirms CAFD before declaring success, and holds the Store if coding didn't re-establish.
- **Stage C — App Store install** (`store-install`, `do_store_install` line ~946). Runs the vendored
  `tools/mgu-store/mgu-install.js` over SSH, passing `--host <ip>` (so it does **not** self-discover /
  does not hit the Windows `ssh -b` path). `--force-coding` available for base units whose coding check
  misreads.
- **Stage D — styles/sources** (`install-ridetube`, `install-idrive-apps`, `install-our-apps`; the
  Pocket box also has an `add-source` action in `pocket_server.py`).

SSH to the car goes through the **system OpenSSH client** with legacy `ssh-rsa` re-enabled (the head
unit only offers ssh-rsa host keys; see `rsaOpts` in `tools/mgu-store/mgu-install.js`). That's why the
desktop app has none of the SSH-backend trouble the Swift iOS port had.

---

## 4. Vendored upstreams & local patches (summary of `UPSTREAM.md`)

Each upstream is copied unchanged **except** the patches noted. When re-syncing, **re-apply these
patches** — this is the single most error-prone maintenance task.

| Vendored tree | Upstream | Pinned commit | Licence | Local patches to preserve |
|---|---|---|---|---|
| `tools/idrive7-8-ssh-root/` | `cauliflowermossgrape/idrive7-8-ssh-root` | `6d4928e` (+ cherry-picked `e1d0bdd` programming-mode guard) | The Unlicense (public domain) | none in code (installer is the front end) |
| `tools/mgu-store/` (only `mgu-install.js`, `sources.json`, LICENSE, THIRD_PARTY_NOTICES) | `robertnisipeanu/mgu-store` | `648c787` | **GPL-3.0** | (1) `--force-coding` option; (2) broadened `CODING_CHECK` oap-mainapp detection — both marked in-file |
| `idrive7-apps/` | upstream apps kit | `8213223` | per upstream | `MGU_NO_DOCKER` lines in `kit/tools/make_kit.py` (`pick_renderer`, no-prompt `ask()`) |

**Re-sync recipe** (from `UPSTREAM.md` §"Updating to newer upstream versions"): clone `--depth 1`;
tar-copy the tree excluding `.git`, `build`, `dist`, `data/enrollments`, `data/logs` (keep
`data/assets/`); re-apply the patches above; update the commit hash in `UPSTREAM.md`; bump `VERSION`;
re-run tests; `python3 installer/make_client_package.py`.

**Removed:** the BeeM-Flash / Wireless-Bridge tab and functions were removed (task #19). `UPSTREAM.md`
may still mention BeeM-Flash — treat that as stale unless re-added.

---

## 5. Secrets model (do not break this)

- The real `27 02` signing credential lives **only on the maintainer's own machine** (an uncommitted
  local file / the `# <-- SWAP` seam in `signer/`). It is **never committed, never put in a client zip,
  never in CI.** Client builds ship with the bench key only and cannot self-restore real coding.
- `make_client_package.py` excludes keys, the BMW SDK, and Pocket code from the PC zip (and vice-versa).
- Never add a secret to the repo, a zip, or a CI log. If a task seems to need one, stop and ask the user.

---

## 6. Build & release

```bash
# tests first (see §7), then:
python3 installer/make_client_package.py            # both zips → dist/
python3 installer/make_client_package.py --pc       # PC installer only
python3 installer/make_client_package.py --pocket   # Pocket box only
# → dist/Bimmhacks-MGU-Installer-<version>.zip
# → dist/Bimmhacks-Pocket-<version>.zip
```

Version lives in one place: `VERSION = '...'` at `installer/bimmhacks_installer.py:38`
(`make_client_package.py` reads it). Bump it for every client-facing change.

---

## 7. Testing (runs on Linux/macOS/Windows — no car needed)

The suite drives a **fake car** (`installer/tests/fake_enet.py`) and a fake SSH server
(`installer/tests/fake_ssh.sh`), so every path is exercised offline. CI
(`.github/workflows/client-package.yml`) runs them on every push. Key tests:

- `test_coding_backup.py`, `test_coding_restore.py`, `test_coding_signer.py`, `test_coding_external.py`
  — the coding engine + signer + external-tool cascade.
- `test_root_enable.py`, `test_guards.py`, `test_base.py` — root/flash flow + the backup-confirm and
  valid-VIN gates + iDrive-7-Base path.
- `test_store_source.py`, `test_store_updater.py`, `test_mgu_check.py` — Store install + sources +
  coding check (uses `updater_harness.js`, `unit_add_source.js`).
- `test_one_click.py`, `test_restart.py`, `test_noninteractive.py`, `test_pocket.py`,
  `test_pid_capture.py` — one-click chain, restart-and-wait, no-prompt mode, Pocket server, PID capture.
- `test_backup_compare.py`, `test_obd_reports.py`, `test_desktop_ui.py` (v1.32–1.33) — backup
  comparison, the offline OBD report viewer, and desktop-UI behaviour.
- `check_desktop_package.py`, `check_pocket_mobile.py`, `check_pocket_sync.py` — package/mobile smoke
  checks (the packaged zip extracts and runs; Pocket mobile page + sync).
- `installer/tests/desktop_shots.py` regenerates the README screenshots (Segoe UI, native dialogs).

Run locally: `pip install cryptography` then `python installer/tests/test_<name>.py`. CI also runs the
Node Tuner/PID tests under `idrive7-apps/kit/tools/`.

---

## 8. Conventions

- **Branch:** work on `claude/friendly-mccarthy-mq2sgj`; push only there without explicit permission.
  Don't open a PR unless the user asks.
- **Commit footer:** end commit messages with the attribution lines the session reminder gives at commit
  time (the co-author line names the current model; it changes if the model is switched).
- GUI style was deliberately simplified to "look less like AI" (task #16); keep that restrained look.
- The activity-log box was enlarged (task #17); one-click installs renderer + uplink by default like the
  multi-click Store step (task #18).

---

## 9. Pending work (identified but not yet applied)

**Re-sync `tools/idrive7-8-ssh-root/` from upstream `6d4928e` → `25ec75a`** to pull in a real Windows
bug fix:

- **`25ec75a` "ENET discovery (#99)"** fixes `mgu7/discovery.py windows_broadcast_addresses()`, which
  read each Windows adapter address **little-endian** (reversing octets, e.g. `192.168.0.43/24` →
  `43.0.168.255`), so per-adapter directed broadcasts went to garbage and only the hardcoded link-local
  fallback reached the car. Fix: big-endian read, drop loopback, add `no_gateway_hint()` /
  `interface_ipv4s()` for a targeted "no car found" diagnostic; wired into `ssh_enable.py`; adds
  `tests/test_discovery.py`. **This reaches our users** because the installer runs the root step with
  `gateway='auto'` (no `--gateway`), so the tool self-discovers. (A GUI overflow fix `#106` in the same
  commit is vendored-but-unused — our installer is the front end.)
- `ed80194`, `b81ee6b` are README-only (audio faults after flashing; prefer E-Sys over BimmerCode).

**Optional, same change:** `tools/mgu-store/mgu-install.js` upstream `ab4291c` fixes a parallel Windows
`ssh -b` "Invalid argument" bug — **low impact for us** because `do_store_install` passes `--host`, so
the bind path is never taken. Include only as hardening, re-applying the two mgu-store local patches.

Then bump `VERSION` (from `1.33.0` → `1.34.0`), update `UPSTREAM.md` pins, re-run the suite, rebuild the
zips.

`idrive7-apps` has 705 upstream commits but none touch the installer or the `MGU_NO_DOCKER` patch — out
of scope for a desktop fix.

---

## 10. Gotchas

- This Linux dev container can run **all Python/Node tests and the packager**; it cannot run Windows or
  Xcode. Windows-specific behaviour (the discovery fix above, OpenSSH `+ssh-rsa`, `ssh -b`) must be
  reasoned about from code + the upstream tests, or verified on a real Windows PC by the user.
- Real-car steps (flash, restore) are the **user's bench gate** — never claim a flash/restore path is
  validated without the user confirming on hardware.
- `root-flash` on an iDrive 7 **Base** unit has a brick risk gated by a BTLD check; `--force` skips it
  (dangerous) — leave the gate in place.
