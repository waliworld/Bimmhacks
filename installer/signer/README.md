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

## Bench mode (test the signing plumbing before you have the real credential)

You can prove the whole signing path **today**, with a throwaway key, before you secure BMW's credential:

```sh
python3 installer/signer/bench_key.py --make-bench-key ~/.bimmhacks/mgu-sign-key.json
```

This writes a **bench** key file (a throwaway RSA keypair) and prints its public PEM. With it in place,
`mgu-sign` produces a **real** 132-byte `27 02` signature over the seed, and the installer auto-uses it.
It verifies against the bench/fake car in the tests (`FakeCar(verify_pubkey=…)`), so the full
seed → sign → verify → write path and the payload shape are proven end to end — **a real head unit rejects
a bench signature, so it never codes a real car.** `python3 installer/mgu_coding_signer.py` labels it
plainly — *"local BENCH key (test only - a real car rejects its signatures)"* — so you can't mistake it for
the real thing.

## Bundled signer and production readiness

The installer already connects the authorization step to the NCD write and ships `installer/signer/mgu-sign`.
The bundled signer implements bench signing. Production use requires a supported signing implementation and
an authorized credential. The app discovers the bundled signer when it finds a local credential file, and the
head unit validates authorization at write time. CAFD recovery is checked separately after writing.

**One-click safety check.** The installer excludes the bundled example paths from automatic restore, even
when a local key file exists. Standalone bench tests remain available. If automatic restore is selected and
no compatible configuration is available, One-click saves the backup and stops before flashing.

For existing integrations, the installer reads `installer/mgu-coding-signer.json` locally.
The configuration and credentials stay out of the client package. An offline check can detect a
missing executable or a bundled example. Only the vehicle can confirm authorization.

## The contract

The installer calls your signer with the seed as lowercase hex and reads the full `27 02` payload back:

- **command** signer: `command` argv with `{seed_hex}` substituted; the process **prints the payload**
  (hex, or base64 if `"encoding": "base64"`) to stdout and exits 0. Non-zero exit = refusal.
- **http** signer (your team is the gate): POST `{ "seed_hex": "<hex>" }` to `url`; reply
  `{ "key_hex": "<hex of the full payload>" }`. Add auth with `headers`.

The payload is the bytes sent **after** `27 02`: `00 00 00 20` followed by the 128 signature bytes.

## The stub

`installer/signer/mgu-sign` is a reference stub with a clearly-marked `sign_with_credential()` TODO and a
`load_credential()` that reads your on-machine key file. Until you wire the real signing routine in, it
prints a **well-formed placeholder** and warns on stderr — a real car rejects it at `27 02` (safe: nothing
is written), but it lets the fake-car tests exercise the whole pipeline. It contains **no secret**. Keep
your credential in the key file (`~/.bimmhacks/mgu-sign-key.json` or `$BIMMHACKS_MGU_SIGN_KEY`); never
commit or package it.

## What counts as a verified restore

Keep the original backup and its manifest. A successful signer call alone cannot establish recovery.
The installer compares every saved coding block and every expected CAFD identifier and version.
If coding matched before reset, verify again after restart. One-click runs this check automatically
when the Store step is selected. Otherwise select the original backup and run **Verify coding**.

A missing CAFD, different version, unreadable block, or changed value leaves recovery unconfirmed.
If the CAFD is missing, arrange supported service recovery before relying on the saved coding values.
A vehicle-order reset may leave out custom settings. See the [client guide](../../CLIENT-GUIDE.md).
