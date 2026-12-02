# Bimmhacks MGU Installer — v1.29.0 (stored BETA)

Frozen snapshot of the one-click MGU tool. **Everything works with no Autel except the one coding-write
credential (the SecurityAccess `27 02` signature).** Wire that in and the whole loop closes.

- **Version:** 1.29.0
- **Frozen:** 2026-12-02
- **Commit:** `af09d50` on branch `claude/friendly-mccarthy-mq2sgj`
- **Tag:** `v1.29.0-beta`
- **Artifacts in this folder:**
  - `Bimmhacks-MGU-Installer-1.29.0.zip` — the PC / laptop installer (GUI + CLI)
  - `Bimmhacks-Pocket-1.29.0.zip` — the Pocket box build (same tool + box software)

## What works today — no Autel

| Step | Credential? | State |
|------|-------------|-------|
| Identify car (VIN + head unit from one status read) | no | ✅ |
| Back up coding → real `.ncd` (Motorola S-record, `0x22`) | **no** | ✅ keyless |
| Flash + enable SSH over ENET | no | ✅ |
| Restore mechanics (`0x2E`, finalise `31 01 0F01`, short-VIN, `11 01`, `14`) | no | ✅ |
| Safety gates (CAFD-versions + VIN match, writes only DIDs it read) | no | ✅ |
| Verify / Dry-run (never write) | no | ✅ |
| One-click orchestration (backup → flash → restore → restart → store) | no | ✅ |
| App Store install | no | ✅ |
| **SecurityAccess `27 02` signature (the coding-write unlock)** | **YES** | ⚠️ **wire your signer** |

The over-the-wire protocol (read `22`, write `2E`, the `.ncd` SREC format) is **verified**. Reading /
backing up coding needs no credential at all.

## The one thing that needs to work — the sign key

Writing coding needs SecurityAccess. On HU_MGU the `27 02` response is a **~132-byte cryptographic
signature** over the 8-byte seed (`00 00 00 20` + 128 bytes), produced by BMW's signing credential — **not**
a pasteable key and **not** a seed→key formula. So the installer holds no credential and **delegates** each
seed to a signer the operator runs.

**To make this beta write coding with no Autel:**

1. `cp installer/mgu-coding-signer.sample.json installer/mgu-coding-signer.json`
2. Point its `command` at the absolute path of `installer/signer/mgu-sign`.
3. Replace the `sign()` body in `installer/signer/mgu-sign` with your real signer (the thing that already
   produces the `27 02` response offline on the coding laptop). It must return the full 132-byte payload.
4. Check: `python3 installer/mgu_coding_signer.py` → "Coding signer configured".

Until `sign()` is wired, the stub prints a **placeholder** (a real car safely rejects it at `27 02` —
nothing is written) so the whole pipeline can be tested against the fake car first. Full details:
`installer/signer/README.md`.

Nothing in this folder — or in the shipped zips — contains a BMW credential. The real
`mgu-coding-signer.json` is git-ignored and never packaged.

## Next version (planned)

One-click stays one-click, with a **small explicit handoff step** that calls **another tool** for the
`27` unlock (and/or the backup/restore itself) instead of this tool doing it. This beta is the reference
the next version is measured against — keep it as the known-good "everything but the sign key" baseline.
