#!/usr/bin/env python3
"""The BENCH signer (installer/signer/bench_key.py) end to end: a throwaway RSA key signs the seed, and a
fake car that TRUSTS that key VERIFIES the real signature. Never a real car.

    python3 installer/tests/test_bench_sign.py

This proves, before the real BMW credential exists:
  - sign()/verify() round-trip: a bench signature is a well-formed 132-byte payload that verifies over its
    seed, and does not verify over a different seed;
  - the installer's AUTO signer (no config, just the on-machine bench key) produces a verifiable signature;
  - a full restore against a VERIFYING fake car succeeds - the 27 02 the signer emits actually verifies, the
    coding is written, security access is granted exactly once;
  - a signature from the WRONG key is rejected by the verifying car (nothing is written).
Needs the `cryptography` package (already an installer dependency).
"""
import importlib.util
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
sys.path.insert(0, os.path.join(REPO, 'installer', 'signer'))
sys.path.insert(0, SSHROOT)

HAVE_CRYPTO = importlib.util.find_spec('cryptography') is not None
VIN = 'WBA12345678901234'


def quiet(_m):
    pass


def loopback_discovery():
    from mgu7 import discovery
    real = discovery.discover
    discovery.discover = lambda *a, **k: real(*a, broadcasts=['127.0.0.1'], **k)
    return real


@unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
class BenchSigner(unittest.TestCase):
    def setUp(self):
        import bench_key
        self.bk = bench_key
        self.d = tempfile.mkdtemp(prefix='bench-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.cred = bench_key.generate()
        self.pub = bench_key.public_pem(self.cred)
        self.keyf = os.path.join(self.d, 'mgu-sign-key.json')
        with open(self.keyf, 'w') as f:
            json.dump(self.cred, f)
        # wire the installer's AUTO signer at this bench key, with no explicit mgu-coding-signer.json
        self._conf = os.environ.get('BIMMHACKS_CODING_SIGNER')
        self._key = os.environ.get('BIMMHACKS_MGU_SIGN_KEY')
        os.environ['BIMMHACKS_CODING_SIGNER'] = os.path.join(self.d, 'none.json')
        os.environ['BIMMHACKS_MGU_SIGN_KEY'] = self.keyf
        self.addCleanup(self._restore)
        from mgu7 import discovery
        self._real_discover = discovery.discover
        self.addCleanup(setattr, discovery, 'discover', self._real_discover)

    def _restore(self):
        for k, v in (('BIMMHACKS_CODING_SIGNER', self._conf), ('BIMMHACKS_MGU_SIGN_KEY', self._key)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_sign_verify_round_trip(self):
        seed = bytes.fromhex('2736b0c6c11a554f')
        payload = self.bk.sign(seed, self.cred)
        self.assertEqual(len(payload), 132)
        self.assertTrue(payload.startswith(bytes.fromhex('00000020')))
        self.assertTrue(self.bk.verify(seed, payload, self.pub))
        self.assertFalse(self.bk.verify(bytes.fromhex('0000000000000000'), payload, self.pub),
                         'a signature must not verify over a different seed')
        self.assertFalse(self.bk.verify(seed, payload, self.bk.public_pem(self.bk.generate())),
                         'and not under a different key')

    def test_installer_auto_signer_is_verifiable(self):
        import mgu_coding_signer as sg
        self.assertTrue(sg.is_available(), 'the on-machine bench key makes the signer auto-available')
        seed = b'\xA1\xB2\xC3\xD4'
        payload = sg.sign_seed(seed)                       # runs the bundled mgu-sign in bench mode
        self.assertTrue(self.bk.verify(seed, payload, self.pub))

    def test_restore_against_a_verifying_fake_car(self):
        from fake_enet import FakeCar
        import coding_backup as cb
        loopback_discovery()
        with FakeCar(vin=VIN, verify_pubkey=self.pub) as car:
            snap = cb.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
            path = cb.write(snap, self.d, log=quiet)
            bk = cb.load_backup(path[:-4] + '.json')
            car.coding_store[0x3000] = b'\x00\x00\x00\x00'   # a flash wiped the coding
            r = cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True)   # auto bench signer
            self.assertEqual(r['failed'], [])
            self.assertEqual(car.security_ok, 1, 'the car VERIFIED the real bench signature, once')
            self.assertEqual(car.coding_store[0x3000], b'\x11\x22\x33', 'the coding is written back')

    def test_wrong_key_is_rejected_by_the_verifying_car(self):
        from fake_enet import FakeCar
        import coding_backup as cb
        other_pub = self.bk.public_pem(self.bk.generate())   # the car trusts a DIFFERENT key
        loopback_discovery()
        with FakeCar(vin=VIN, verify_pubkey=other_pub) as car:
            snap = cb.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
            path = cb.write(snap, self.d, log=quiet)
            bk = cb.load_backup(path[:-4] + '.json')
            with self.assertRaises(cb.CodingError):
                cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True)
            self.assertEqual(car.security_ok, 0, 'a signature under the wrong key is rejected; no write')


@unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
class BenchKeyCli(unittest.TestCase):
    def test_make_bench_key_writes_a_key_and_prints_the_public_pem(self):
        import subprocess
        d = tempfile.mkdtemp(prefix='benchcli-')
        self.addCleanup(shutil.rmtree, d, True)
        keyf = os.path.join(d, 'mgu-sign-key.json')
        tool = os.path.join(REPO, 'installer', 'signer', 'bench_key.py')
        r = subprocess.run([sys.executable, tool, '--make-bench-key', keyf],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('PUBLIC KEY', r.stdout)
        self.assertTrue(os.path.isfile(keyf))
        with open(keyf) as f:
            cred = json.load(f)
        self.assertEqual(cred.get('type'), 'bench')
        self.assertIn('BENCH', r.stderr)                    # loud that it is test-only


if __name__ == '__main__':
    unittest.main(verbosity=2)
