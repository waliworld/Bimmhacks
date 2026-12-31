# External coding tool (full backup / restore handoff)

This is the **full handoff**: instead of this installer doing the coding backup / write, it hands the
whole step to **another tool you run** (your coding utility — Autel / E-Sys / a vendored CLI / a local
service). One-click **auto-invokes** it as a subprocess (or an HTTP call) at the right moment and waits
for it — no human step. Nothing here holds a BMW credential; the credential lives inside your tool.

This is the sibling of the **coding signer** (`installer/signer/`). The difference:

- **Coding signer** — the tool answers only the SecurityAccess seed (`27 02`); *we* still do the `0x2E`
  write and the gates. Smallest handoff, we stay in control of the write.
- **External coding tool (here)** — your tool does the **whole backup and/or restore**; we only
  orchestrate (identify → [tool backs up] → flash → [tool restores] → store).

## The per-car cascade

One-click picks what to use per car, by what's configured — no flag needed:

```
Backup:   keyless 0x22 read (always, no credential)
          └─ if that gets versions-only AND an external backup tool is configured
             → call the external tool to capture the real .ncd
Restore:  external coding tool, if configured        (your tool writes it)
          └─ else coding signer, if configured        (we write 0x2E, tool signs 27 02)
             └─ else keep the backup and stop before a requested flash
```

The signer option requires a native capture. When Flash and Restore are both selected, One-click stops
before flashing if the matching restore configuration is missing or points to a bundled example.
After an external restore, verify coding and CAFD versions after restart. The Store waits for manual verification.

## Set it up (local command tool)

1. `cp installer/mgu-coding-tool.sample.json installer/mgu-coding-tool.json`
   (git-ignored, never packaged). Configure only the handoff you want — delete the `backup` block to keep
   the keyless backup, delete `restore` to fall back to the signer.
2. Check that the configured executable is available. The bundled `mgu-code-tool` is a test example.
   Its placeholder files and success messages cannot establish recovery.
3. The output of `python3 installer/coding_external.py` lists configured operations. The vehicle still needs
   to authorize the operation and the operator must verify the result.

## Driving E-Sys (batch mode)

E-Sys is the one mainstream coding tool with a scriptable interface — its **client-server batch
mode** (a batch server plus a command-line client that runs **Code FDL** from a saved `.ncd`).
BimmerUtility and BimmerCode are GUI-only, so the adapter can't drive them; keep those for manual
NCD compare / editing.

The `esys-batch` wrapper (`installer/external/esys-batch`) adapts E-Sys' batch call to the contract
above (exit 0, and `RESTORE OK` for a restore). Wire it up:

1. `cp installer/mgu-coding-tool.esys.sample.json installer/mgu-coding-tool.json` and set the
   absolute path to `installer/external/esys-batch`.
2. Give the wrapper E-Sys' **exact batch command** once — the argv is E-Sys-version-specific, so it
   isn't hard-coded. Either export it (placeholders `{vin} {ip} {ncd}` are substituted):

   ```
   BIMMHACKS_ESYS_BACKUP_CMD   = <your E-Sys batch command to READ coding into an .ncd>
   BIMMHACKS_ESYS_RESTORE_CMD  = <your E-Sys batch command to run Code FDL from an .ncd>
   BIMMHACKS_ESYS_TIMEOUT      = 600   # optional
   ```

   or fill the `OPERATOR SEAM` in `esys-batch`. Take the batch command from your E-Sys version's
   own batch/programming docs.
3. `python3 installer/coding_external.py` should then list `backup, restore`.

**Authorization caveat — this is the whole point of delegating.** E-Sys performs the write under
**its own** authorization. For a **secure-coding** ECU the write only goes through with E-Sys'
proper BMW backend / entitled-operator login; without it, E-Sys itself will refuse — Bimmhacks does
not and cannot paper over that. For a module that codes offline, E-Sys' local Code FDL just works.

What `esys-batch` **does not** do, by design: it never enables E-Sys' **local NCD signing**
(`USE_LOCAL_NCD`) and never reads BMW's PSdZData `security/sec_*` key material — that would be
bypassing the protection secure coding enforces, which is out of scope. If a configured command
turns on local signing (in the command or the environment), the wrapper refuses to run it.

## The contract

The installer substitutes these placeholders into the command argv (or HTTP `fields`):

| placeholder | meaning |
|-------------|---------|
| `{vin}` | the 17-char VIN |
| `{ip}` / `{gateway}` | the head unit's ENET IP / the gateway selector |
| `{out_dir}` | the coding-backups folder |
| `{ncd_out}` | the exact path **backup** must write the `.ncd` to (we choose it, inside the backup folder) |
| `{ncd_in}` | the `.ncd` **restore** should write back |
| `{ncd_b64}` | that `.ncd`'s bytes, base64 (handy for an HTTP tool) |
| `{backup_json}` | the backup's `.json` sidecar |

**command** tool: exit 0 = success; a `restore` block may also set `"success_regex"` to require a line
(the stub prints `RESTORE OK`). **http** tool: POST the `fields`; success when the `success_field`
(default `ok`) is truthy.

Nothing in this folder — or in the shipped package — contains a credential. The real
`mgu-coding-tool.json` is git-ignored and never shipped.
