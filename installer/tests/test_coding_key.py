#!/usr/bin/env python3
"""The HU_MGU coding-key slot (installer/mgu_coding_key.py) and its plumbing into the restore engine.

    python3 installer/tests/test_coding_key.py

What it proves (no car, no secret shipped):
  - with no key installed: is_available() is False and seed_to_key raises - so the tool never attempts a
    coding write it cannot do (reading/backup is unaffected)
  - a key installed via mgu-coding-key.json works: seed_to_key reproduces its known pairs and
    is_available() is True ONLY when every known pair matches (a wrong secret stays unavailable)
  - coding_backup.default_security_key() reflects that: None when disabled, a working provider when enabled
  - restore() with no explicit key picks up the installed key and writes end-to-end against the fake car
Needs the `cryptography` package (the restore path imports the root tool).
"""
import binascii
import hashlib
import hmac
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SSHROOT = os.path.join(REPO, 'tools', 'idrive7-8-ssh-root')
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'installer'))
sys.path.insert(0, SSHROOT)

import mgu_coding_key as mk               # noqa: E402
import coding_backup as cb                # noqa: E402
from fake_enet import FakeCar             # noqa: E402

import importlib.util
HAVE_CRYPTO = importlib.util.find_spec('cryptography') is not None
VIN = 'WBA12345678901234'
SECRET = '0123456789abcdef0123456789abcdef'     # a toy secret, test-only
PREFIX = '00000020'


def quiet(_m):
    pass


def payload_for(seed_hex):
    """What our hmac-sha256 config should produce for a seed: prefix + HMAC-SHA256(secret, seed)."""
    mac = hmac.new(binascii.unhexlify(SECRET), binascii.unhexlify(seed_hex), hashlib.sha256).digest()
    return PREFIX + mac.hex()


class KeySlot(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='codingkey-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf = os.path.join(self.d, 'mgu-coding-key.json')
        self._env = os.environ.get('BIMMHACKS_CODING_KEY')
        os.environ['BIMMHACKS_CODING_KEY'] = self.conf
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self._env is None:
            os.environ.pop('BIMMHACKS_CODING_KEY', None)
        else:
            os.environ['BIMMHACKS_CODING_KEY'] = self._env

    def write_conf(self, pairs):
        with open(self.conf, 'w') as f:
            json.dump({'algorithm': 'hmac-sha256', 'secret': SECRET, 'prefix': PREFIX, 'known_pairs': pairs}, f)

    def test_no_key_is_unavailable_and_raises(self):
        self.assertFalse(mk.is_available())
        with self.assertRaises(mk.CodingKeyUnavailable):
            mk.seed_to_key(b'\x01\x02\x03\x04\x05\x06\x07\x08')
        self.assertIsNone(cb.default_security_key())

    def test_installed_key_verifies_and_is_available(self):
        seed = 'A1B2C3D4A1B2C3D4'
        self.write_conf([[seed, payload_for(seed)]])
        self.assertTrue(mk.is_available())
        self.assertEqual(mk.seed_to_key(binascii.unhexlify(seed)).hex(), payload_for(seed))
        prov = cb.default_security_key()
        self.assertTrue(callable(prov))
        self.assertEqual(prov(binascii.unhexlify(seed)).hex(), payload_for(seed))

    def test_a_wrong_known_pair_stays_unavailable(self):
        # the secret/algorithm does not reproduce this pair -> the interlock refuses to enable writes
        self.write_conf([['A1B2C3D4A1B2C3D4', PREFIX + '00' * 32]])
        self.assertFalse(mk.is_available())
        self.assertIsNone(cb.default_security_key())

    def test_no_known_pair_stays_unavailable_even_with_a_secret(self):
        with open(self.conf, 'w') as f:
            json.dump({'algorithm': 'hmac-sha256', 'secret': SECRET, 'prefix': PREFIX}, f)   # no known_pairs
        self.assertFalse(mk.is_available())

    @unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
    def test_restore_uses_the_installed_key_end_to_end(self):
        from mgu7 import discovery
        real = discovery.discover
        discovery.discover = lambda *a, **k: real(*a, broadcasts=['127.0.0.1'], **k)
        self.addCleanup(setattr, discovery, 'discover', real)
        # the fake car's 27 01 seed is fixed; make the config's known pair self-consistent for it
        seed = FakeCar.SEED.hex().upper()
        self.write_conf([[seed, payload_for(seed)]])
        self.assertTrue(mk.is_available())
        with FakeCar(vin=VIN) as car:
            snap = cb.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
            path = cb.write(snap, self.d, log=quiet)
            bk = cb.load_backup(path[:-4] + '.json')
            car.coding_store[0x3000] = b'\x00\x00\x00\x00'       # a flash wiped it
            r = cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True)   # no explicit key -> built-in
            self.assertEqual(r['failed'], [])
            self.assertEqual(car.security_ok, 1)
            self.assertEqual(car.coding_store[0x3000], b'\x11\x22\x33')         # written back
            # the car received exactly the key our provider computed
            sent = [p for _, p in car.requests if p[:2] == b'\x27\x02'][0]
            self.assertEqual(sent[2:].hex(), payload_for(seed))


if __name__ == '__main__':
    unittest.main(verbosity=2)
