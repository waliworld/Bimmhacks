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
a bench signature, so it never codes a real car.** `mgu-sign` prints a loud `BENCH signature …` note so you
can't mistake it for the real thing.

When you secure the real credential, replace the key file and the real branch in `sign_with_credential()`
(where `bench_key` isn't used); nothing else changes.

## Personal / beta build (recommended — zero config, nothing secret in the zip)

`installer/signer/mgu-sign` **ships in the package**, but your credential does **not**. mgu-sign loads it
at run time from an **on-machine key file**, and the installer auto-uses mgu-sign whenever that file is
present — so the *same shipped zip* signs on **your** machine and has **no signer** on a client's.

1. Put your credential in the key file (git-ignored, never packaged):

   ```sh
   mkdir -p ~/.bimmhacks
   # write your key material to ~/.bimmhacks/mgu-sign-key.json
   # (or set BIMMHACKS_MGU_SIGN_KEY to wherever you keep it)
   ```

2. Implement `sign_with_credential(seed, cred)` in `installer/signer/mgu-sign` — produce the `27 02`
   response from the seed using `cred` (the loaded key). Return the **full 132-byte payload**:
   `00 00 00 20` + 128 signature bytes. Do **not** hardcode the credential here; keep it in the key file.

3. Check it:

   ```sh
   python3 installer/mgu_coding_signer.py              # "Coding signer configured: local (…/mgu-sign-key.json)"
   installer/signer/mgu-sign 2736b0c6c11a554f           # prints the 132-byte payload as hex
   ```

That's it — **Restore** and **One-click** now write the coding back with no Autel, on your machine only.
A client who gets the same package has no key file, so the signer is simply absent and they fall back to
Autel / E-Sys. **Why not bake the key into the zip?** A beta zip gets forwarded, and anyone who runs the
client can extract an embedded secret — so an embedded credential = free signing for everyone. Keeping it
in the on-machine key file is the only way "personal only" actually holds.

## Alternative: explicit config (local command or your signing service)

Instead of the on-machine key file you can point `installer/mgu-coding-signer.json` (git-ignored, not
packaged) at a `command` signer, or at your team's **http** signing service so the credential never leaves
your server:

```sh
cp installer/mgu-coding-signer.sample.json installer/mgu-coding-signer.json
# command: absolute path to installer/signer/mgu-sign, or http: your signing service URL + auth
```

Without any signer, the write stops safely at SecurityAccess (nothing is written) and you restore the
saved `.ncd` with Autel / E-Sys / BimmerUtility.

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
