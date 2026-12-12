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
