#!/usr/bin/env python3
"""bench_key.py - a BENCH (test-only) signer for developing the HU_MGU coding signing plumbing WITHOUT
BMW's credential.

It uses a throwaway RSA-1024 keypair that YOU generate. sign() produces a REAL, well-formed 132-byte
`27 02` payload (00 00 00 20 + a 128-byte RSA signature) over the 8-byte seed, and verify() checks it.

Why this exists: a real BMW head unit does NOT trust this key, so a bench signature is REJECTED on a real
car - that is deliberate, it can never code a real car. Its job is to let the fake car
(installer/tests/fake_enet.py) VERIFY a real signature round-trip, so you can prove your
sign_with_credential wiring, the payload shape and the seed -> sign -> verify path BEFORE you hold the real
credential. When you get the real credential you replace the key file and the real signing branch in
installer/signer/mgu-sign; the code path around it does not change.

Key file (JSON, git-ignored, never packaged): {"type": "bench", "private_pem": "<PKCS8 PEM>"}. Make one:

    python3 installer/signer/bench_key.py --make-bench-key [~/.bimmhacks/mgu-sign-key.json]

It writes the bench private key to that path (0600) and prints the PUBLIC key PEM on stdout - that public
PEM is what a bench/fake car is told to trust. Needs the `cryptography` package (already an installer dep).
"""
import json
import os
import sys

PREFIX = bytes.fromhex('00000020')   # the fixed 4-byte prefix HU_MGU expects before the signature
SIG_LEN = 128                        # RSA-1024 signature = 128 bytes -> 132-byte payload with the prefix

try:
    from cryptography.hazmat.primitives.asymmetric import rsa, padding
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.exceptions import InvalidSignature
    HAVE_CRYPTO = True
except Exception:
    HAVE_CRYPTO = False


class BenchKeyError(Exception):
    pass


def _need_crypto():
    if not HAVE_CRYPTO:
        raise BenchKeyError("the 'cryptography' package is required for the bench signer")


def is_bench(cred):
    """True if `cred` (from the key file) is a bench credential."""
    return isinstance(cred, dict) and cred.get('type') == 'bench' and 'private_pem' in cred


def generate():
    """A fresh bench credential dict holding a throwaway RSA-1024 private key (PKCS8 PEM)."""
    _need_crypto()
    key = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode('ascii')
    return {'type': 'bench', 'private_pem': pem}


def _load_private(cred):
    _need_crypto()
    if not is_bench(cred):
        raise BenchKeyError('not a bench key credential (expected {"type":"bench","private_pem":...})')
    return serialization.load_pem_private_key(cred['private_pem'].encode('ascii'), password=None)


def sign(seed, cred):
    """-> PREFIX + a 128-byte RSA signature over `seed`. A BENCH signature: valid for a bench/fake car that
    trusts this key, REJECTED by a real head unit."""
    sig = _load_private(cred).sign(bytes(seed), padding.PKCS1v15(), hashes.SHA256())
    if len(sig) != SIG_LEN:
        raise BenchKeyError('unexpected bench signature length %d (need %d)' % (len(sig), SIG_LEN))
    return PREFIX + sig


def public_pem(cred):
    """The PUBLIC key PEM for a bench credential - what the bench/fake car is told to trust."""
    return _load_private(cred).public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode('ascii')


def verify(seed, payload, pub_pem):
    """True if `payload` (PREFIX + sig) is a valid bench signature over `seed` for the given public PEM."""
    _need_crypto()
    payload = bytes(payload)
    if len(payload) != len(PREFIX) + SIG_LEN or not payload.startswith(PREFIX):
        return False
    pub = serialization.load_pem_public_key(
        pub_pem.encode('ascii') if isinstance(pub_pem, str) else bytes(pub_pem))
    try:
        pub.verify(payload[len(PREFIX):], bytes(seed), padding.PKCS1v15(), hashes.SHA256())
        return True
    except InvalidSignature:
        return False


def main(argv):
    if len(argv) >= 2 and argv[1] == '--make-bench-key':
        path = argv[2] if len(argv) > 2 else os.path.join(
            os.path.expanduser('~'), '.bimmhacks', 'mgu-sign-key.json')
        try:
            cred = generate()
        except BenchKeyError as e:
            sys.stderr.write('bench_key: %s\n' % e)
            return 1
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, 'w', encoding='ascii') as f:
            json.dump(cred, f, indent=2)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        sys.stderr.write('bench_key: wrote a BENCH key to %s (a real car REJECTS its signatures - test '
                         'only). The public PEM to trust in a bench/fake car is on stdout.\n' % path)
        sys.stdout.write(public_pem(cred))
        return 0
    sys.stderr.write('usage: bench_key.py --make-bench-key [key_file_path]\n')
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
