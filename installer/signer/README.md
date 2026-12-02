# Coding signer (SecurityAccess for HU_MGU coding writes)

Reading and **backing up** coding needs no credential — it is plain `0x22`, so the installer does it with
**no Autel**. **Writing** coding needs SecurityAccess (`27 01` → `27 02`), and on HU_MGU the `27 02`
response is a **~132-byte cryptographic signature** over the 8-byte seed (`00 00 00 20` + 128 bytes),
produced by BMW's signing credential.

That means it is **not** a pasteable key and **not** a seed→key formula you can embed:

- it can't be learned from captured seed→key pairs — reproducing one captured pair proves nothing about
  the next seed;
- "it works offline" means the signer holds a private credential locally, not that there's an algorithm
  to copy.

So the installer holds **no credential**. It **delegates** each seed to a signer *you* run and control.
A coding write can therefore only be authorised through your signer — a free copy of the tool can't
self-code. The car itself rejects a bad signature with a UDS negative response, so a mis-configured
signer can never write.

## Set it up (local command signer)

1. Copy the sample config and point it at the stub with an **absolute** path:

   ```sh
   cp installer/mgu-coding-signer.sample.json installer/mgu-coding-signer.json
   # edit "command" to the absolute path of installer/signer/mgu-sign
   ```

   `installer/mgu-coding-signer.json` is **git-ignored** and is **not** included in the shipped package.

2. Wire your real signer into `installer/signer/mgu-sign` — replace the body of `sign()` with the call
   to whatever already produces the `27 02` response offline on your coding laptop (an HSM call, a
   vendored signing tool, a local service — whatever holds the private credential). It must return the
   **full 132-byte payload**: `00 00 00 20` + 128 signature bytes.

3. Check it:

   ```sh
   python3 installer/mgu_coding_signer.py          # "Coding signer configured: type=command"
   installer/signer/mgu-sign 2736b0c6c11a554f       # prints the 132-byte payload as hex
   ```

Once configured, **Restore** and **One-click** write the coding back with no Autel. Without a signer, the
write stops safely at SecurityAccess (nothing is written) and you restore the saved `.ncd` with
Autel / E-Sys / BimmerUtility.

## The contract

The installer calls your signer with the seed as lowercase hex and reads the full `27 02` payload back:

- **command** signer: `command` argv with `{seed_hex}` substituted; the process **prints the payload**
  (hex, or base64 if `"encoding": "base64"`) to stdout and exits 0. Non-zero exit = refusal.
- **http** signer (your team is the gate): POST `{ "seed_hex": "<hex>" }` to `url`; reply
  `{ "key_hex": "<hex of the full payload>" }`. Add auth with `headers`.

The payload is the bytes sent **after** `27 02`: `00 00 00 20` followed by the 128 signature bytes.

## The stub

`installer/signer/mgu-sign` is a reference stub with a clearly-marked `sign()` TODO. Until you wire a real
credential in, it prints a **well-formed placeholder** and warns on stderr — a real car rejects it at
`27 02` (safe: nothing is written), but it lets the fake-car tests exercise the whole pipeline. It
contains **no secret**. Keep your credential on this machine with the signer; never commit it.
