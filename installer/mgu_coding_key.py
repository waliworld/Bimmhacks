#!/usr/bin/env python3
"""mgu_coding_key.py - the HU_MGU SecurityAccess seed->key for CODING WRITES (27 01 -> 27 02).

Reading coding (the backup) needs NO key - it is plain 0x22. Only WRITING coding back (restore) needs
SecurityAccess. On HU_MGU that key is computed OFFLINE from the seed (the coding utility does it over the
ENET/Ethernet link with no internet), so it is a LOCAL transform - a function of the 8-byte seed, plus
whatever constant/secret the utility carries. That makes it implementable here; it just cannot be guessed.

=========================  HOW TO TURN ON NO-AUTEL RESTORE  =========================
Fill in ONE of these with what the coding agent reverse-engineered, then the installer starts doing real
coding writes in One-click and on the Restore button - no Autel, no E-Sys:

  A) Code: implement seed_to_key() below directly (best for a custom/BMW-specific routine).
  B) Data: drop `mgu-coding-key.json` next to this file (git-ignored - it holds a credential):
         { "algorithm": "hmac-sha256",   // or "sha256-suffix" / "sha256-prefix"
           "secret":    "<hex of the embedded key/constant>",
           "prefix":    "00000020",       // bytes sent before the 32-byte key (0x20 = length 32); "" if none
           "known_pairs": [ ["<seed hex>", "<full 27 02 payload hex>"], ... ] }

AND put at least one REAL captured pair in KNOWN_PAIRS (or json.known_pairs): the 8-byte seed from a
`27 01` reply and the EXACT bytes that followed `27 02` on the wire. is_available() returns True only when
seed_to_key reproduces EVERY known pair byte-for-byte - so a wrong or missing algorithm can never make the
tool attempt a write. (The car also rejects a bad key with an NRC, so there are two independent guards.)

Contract: seed_to_key(seed: bytes) -> the bytes to send AFTER `27 02` (include any length prefix, e.g.
`00 00 00 20` + the 32-byte key = 36 bytes). CodingProtocol sends b"\\x27\\x02" + seed_to_key(seed).
The secret must NEVER be committed - keep it in mgu-coding-key.json (git-ignored) or local to the machine.
"""
import binascii
import hashlib
import hmac
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# Real captured (seed_hex, full-27-02-payload_hex) pairs. Also loadable from the json's "known_pairs".
KNOWN_PAIRS = []


class CodingKeyUnavailable(Exception):
    pass


def conf_path():
    """Where the (git-ignored) credential lives: $BIMMHACKS_CODING_KEY or mgu-coding-key.json beside this."""
    return os.environ.get('BIMMHACKS_CODING_KEY') or os.path.join(HERE, 'mgu-coding-key.json')


def _conf():
    try:
        with open(conf_path(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def seed_to_key(seed):
    """seed: bytes (8 bytes on HU_MGU). -> the bytes to send after `27 02` (incl. any length prefix).
    Raises CodingKeyUnavailable until a real transform is installed (code here or mgu-coding-key.json)."""
    seed = bytes(seed)

    # --- (A) implement a custom/BMW-specific routine here and `return` it -------------------------
    # e.g.  return bytes.fromhex('00000020') + some_routine(seed, SECRET)

    # --- (B) or drive it from mgu-coding-key.json (standard hash shapes) --------------------------
    conf = _conf()
    algo, secret_hex = conf.get('algorithm'), conf.get('secret')
    if algo and secret_hex is not None:
        secret = binascii.unhexlify(secret_hex)
        prefix = binascii.unhexlify(conf.get('prefix', ''))
        if algo == 'hmac-sha256':
            return prefix + hmac.new(secret, seed, hashlib.sha256).digest()
        if algo == 'sha256-suffix':
            return prefix + hashlib.sha256(seed + secret).digest()
        if algo == 'sha256-prefix':
            return prefix + hashlib.sha256(secret + seed).digest()
        raise CodingKeyUnavailable('unknown algorithm %r in %s' % (algo, conf_path()))

    raise CodingKeyUnavailable(
        'No HU_MGU coding key is installed, so a coding WRITE is not possible from this tool yet. Install '
        'the seed->key the coding agent decoded (see installer/mgu_coding_key.py), or restore the saved '
        '.ncd with Autel / E-Sys / BimmerUtility. Reading/backing up coding needs no key and still works.')


def _known_pairs():
    pairs = list(KNOWN_PAIRS)
    for s, k in (_conf().get('known_pairs') or []):
        pairs.append((s, k))
    return pairs


def is_available():
    """True only if a key is installed AND seed_to_key reproduces every known (seed -> 27 02 payload)
    pair byte-for-byte. With no known pair it returns False - the tool will not attempt a write it cannot
    prove it can do."""
    pairs = _known_pairs()
    if not pairs:
        return False
    try:
        for s, k in pairs:
            if seed_to_key(binascii.unhexlify(s)) != binascii.unhexlify(k):
                return False
    except Exception:
        return False
    return True


def self_test(log=print):
    """Report whether the key is installed and verifies, for a quick check after dropping it in."""
    pairs = _known_pairs()
    if not pairs:
        log('No coding key installed (no known seed->key pairs). Restore writes are disabled; backup still works.')
        return False
    ok = is_available()
    log('Coding key: %s against %d known pair(s).' % ('VERIFIED' if ok else 'INSTALLED BUT DID NOT MATCH', len(pairs)))
    return ok


if __name__ == '__main__':
    import sys
    sys.exit(0 if self_test() else 1)
