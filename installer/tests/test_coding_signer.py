#!/usr/bin/env python3
"""The HU_MGU coding SIGNER slot (installer/mgu_coding_signer.py) and its plumbing into restore.

    python3 installer/tests/test_coding_signer.py

Background: the 27 02 SecurityAccess response is a ~132-byte signature over the seed (BMW signed security
access), produced by a private credential - so the installer holds NO key and DELEGATES each seed to a
signer the operator configures. These tests use a tiny local 'command' signer (a python one-liner) in
place of a real signing service.

What it proves (no car, no credential):
  - no signer configured: is_available() False, sign_seed raises, default_security_key() is None - so the
    tool never attempts a write it cannot authorise (reading/backup is unaffected)
  - a configured command signer: is_available() True, sign_seed returns exactly what the signer emits, and
    default_security_key() returns a working provider
  - restore() with no explicit key delegates to the configured signer and writes end-to-end
Needs the `cryptography` package (the restore path imports the root tool).
"""
import binascii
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

import mgu_coding_signer as sg            # noqa: E402
import coding_backup as cb                # noqa: E402
from fake_enet import FakeCar             # noqa: E402

import importlib.util
HAVE_CRYPTO = importlib.util.find_spec('cryptography') is not None
VIN = 'WBA12345678901234'

# a deterministic stand-in signature: the 00000020 prefix + 128 bytes derived from the seed hex. A REAL
# signer returns an RSA-class signature; the fake car accepts any value, so this only has to be well-formed.
SIGNER_SNIPPET = (
    "import sys,hashlib;"
    "s=sys.argv[1];"
    "h=(hashlib.sha256(bytes.fromhex(s)).digest()*4)[:128];"
    "print('00000020'+h.hex())"
)


def quiet(_m):
    pass


def expected_payload(seed_hex):
    import hashlib
    h = (hashlib.sha256(binascii.unhexlify(seed_hex)).digest() * 4)[:128]
    return '00000020' + h.hex()


class SignerSlot(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='codingsigner-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf = os.path.join(self.d, 'mgu-coding-signer.json')
        self._env = os.environ.get('BIMMHACKS_CODING_SIGNER')
        os.environ['BIMMHACKS_CODING_SIGNER'] = self.conf
        self.addCleanup(self._restore_env)
        # pin the personal-credential path to a NONEXISTENT file so auto-detect stays off unless a test
        # opts in (otherwise a real ~/.bimmhacks/mgu-sign-key.json on the dev box could flip is_available).
        self._keyenv = os.environ.get('BIMMHACKS_MGU_SIGN_KEY')
        os.environ['BIMMHACKS_MGU_SIGN_KEY'] = os.path.join(self.d, 'no-key.json')
        self.addCleanup(self._restore_keyenv)

    def _restore_env(self):
        if self._env is None:
            os.environ.pop('BIMMHACKS_CODING_SIGNER', None)
        else:
            os.environ['BIMMHACKS_CODING_SIGNER'] = self._env

    def _restore_keyenv(self):
        if self._keyenv is None:
            os.environ.pop('BIMMHACKS_MGU_SIGN_KEY', None)
        else:
            os.environ['BIMMHACKS_MGU_SIGN_KEY'] = self._keyenv

    def write_command_signer(self):
        with open(self.conf, 'w') as f:
            json.dump({'type': 'command',
                       'command': [sys.executable, '-c', SIGNER_SNIPPET, '{seed_hex}'],
                       'encoding': 'hex'}, f)

    def test_no_signer_is_unavailable_and_raises(self):
        self.assertFalse(sg.is_available())
        with self.assertRaises(sg.CodingSignerError):
            sg.sign_seed(b'\x01\x02\x03\x04\x05\x06\x07\x08')
        self.assertIsNone(cb.default_security_key())

    def test_command_signer_is_used(self):
        self.write_command_signer()
        self.assertTrue(sg.is_available())
        seed = b'\x27\x36\xb0\xc6\xc1\x1a\x55\x4f'
        self.assertEqual(sg.sign_seed(seed).hex(), expected_payload(seed.hex()))
        prov = cb.default_security_key()
        self.assertTrue(callable(prov))
        self.assertEqual(prov(seed).hex(), expected_payload(seed.hex()))

    def test_personal_build_auto_signs_when_a_local_key_is_present(self):
        # the "ships in the package for personal use" path: NO mgu-coding-signer.json, but a credential file
        # on this machine -> the bundled installer/signer/mgu-sign is auto-used. (It has no real signing
        # routine wired here, so it emits a well-formed placeholder - a real car would reject it; what this
        # proves is the AUTO-WIRING: harness ships, key on machine -> signer active, no config needed.)
        keyf = os.path.join(self.d, 'mgu-sign-key.json')
        with open(keyf, 'w') as f:
            json.dump({'demo': True}, f)
        os.environ['BIMMHACKS_MGU_SIGN_KEY'] = keyf        # the on-machine credential is present now
        self.assertTrue(sg.is_available(), 'a personal build with its key on the machine has a signer')
        payload = sg.sign_seed(b'\x27\x36\xb0\xc6\xc1\x1a\x55\x4f')
        self.assertEqual(len(payload), 132)
        self.assertTrue(payload.startswith(b'\x00\x00\x00\x20'))

    def test_client_build_has_no_signer_without_a_local_key(self):
        # the SAME package on a client's machine: no config, no credential file -> no signer, clean fallback
        self.assertFalse(sg.is_available())
        with self.assertRaises(sg.CodingSignerError):
            sg.sign_seed(b'\x01\x02\x03\x04\x05\x06\x07\x08')
        self.assertIsNone(cb.default_security_key())

    def test_a_signer_type_without_its_field_is_unavailable(self):
        with open(self.conf, 'w') as f:
            json.dump({'type': 'http'}, f)          # no url
        self.assertFalse(sg.is_available())
        with open(self.conf, 'w') as f:
            json.dump({'type': 'command'}, f)       # no command
        self.assertFalse(sg.is_available())

    @unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
    def test_restore_delegates_to_the_signer_end_to_end(self):
        from mgu7 import discovery
        real = discovery.discover
        discovery.discover = lambda *a, **k: real(*a, broadcasts=['127.0.0.1'], **k)
        self.addCleanup(setattr, discovery, 'discover', real)
        self.write_command_signer()
        with FakeCar(vin=VIN) as car:
            snap = cb.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
            path = cb.write(snap, self.d, log=quiet)
            bk = cb.load_backup(path[:-4] + '.json')
            car.coding_store[0x3000] = b'\x00\x00\x00\x00'       # a flash wiped it
            r = cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True)   # no explicit key -> signer
            self.assertEqual(r['failed'], [])
            self.assertEqual(car.security_ok, 1)
            self.assertEqual(car.coding_store[0x3000], b'\x11\x22\x33')
            # the car received exactly the signature our signer produced for its seed
            sent = [p for _, p in car.requests if p[:2] == b'\x27\x02'][0]
            self.assertEqual(sent[2:].hex(), expected_payload(FakeCar.SEED.hex()))


class ShippedStub(unittest.TestCase):
    """The reference local-command signer installer/signer/mgu-sign (shipped, holds no credential)."""

    STUB = os.path.join(REPO, 'installer', 'signer', 'mgu-sign')

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='stubsigner-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf = os.path.join(self.d, 'mgu-coding-signer.json')
        self._env = os.environ.get('BIMMHACKS_CODING_SIGNER')
        os.environ['BIMMHACKS_CODING_SIGNER'] = self.conf
        self.addCleanup(lambda: (os.environ.__setitem__('BIMMHACKS_CODING_SIGNER', self._env)
                                 if self._env is not None
                                 else os.environ.pop('BIMMHACKS_CODING_SIGNER', None)))
        self._keyenv = os.environ.get('BIMMHACKS_MGU_SIGN_KEY')
        os.environ['BIMMHACKS_MGU_SIGN_KEY'] = os.path.join(self.d, 'no-key.json')   # no credential by default
        self.addCleanup(lambda: (os.environ.__setitem__('BIMMHACKS_MGU_SIGN_KEY', self._keyenv)
                                 if self._keyenv is not None
                                 else os.environ.pop('BIMMHACKS_MGU_SIGN_KEY', None)))

    def _run_stub(self, seed_hex='2736b0c6c11a554f'):
        import subprocess
        return subprocess.run([sys.executable, self.STUB, seed_hex],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)

    def test_stub_prints_a_well_formed_132_byte_payload(self):
        r = self._run_stub()
        self.assertEqual(r.returncode, 0, r.stderr)
        payload = binascii.unhexlify(r.stdout.strip())
        self.assertEqual(len(payload), 132)                 # 00 00 00 20 + 128 signature bytes
        self.assertTrue(payload.startswith(b'\x00\x00\x00\x20'))
        self.assertIn('placeholder', r.stderr.lower())      # a test placeholder until a credential is present
        self.assertIn('no credential', r.stderr)            # no key file -> says so

    def test_stub_loads_an_on_machine_credential_file(self):
        # with a credential file present the stub LOADS it (the real signing routine is still the operator's
        # TODO, so it still placeholders - but the message shows it found the key, not "no credential").
        keyf = os.path.join(self.d, 'key.json')
        with open(keyf, 'w') as f:
            f.write('{"demo": true}')
        os.environ['BIMMHACKS_MGU_SIGN_KEY'] = keyf
        r = self._run_stub()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(binascii.unhexlify(r.stdout.strip())), 132)
        self.assertIn('not wired', r.stderr)                # key found, sign_with_credential() still TODO
        self.assertNotIn('no credential', r.stderr)

    def test_stub_rejects_a_bad_seed(self):
        import subprocess
        r = subprocess.run([sys.executable, self.STUB, 'nothex'],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertNotEqual(r.returncode, 0)

    def test_installer_drives_the_stub_through_the_config(self):
        with open(self.conf, 'w') as f:
            json.dump({'type': 'command',
                       'command': [sys.executable, self.STUB, '{seed_hex}'], 'encoding': 'hex'}, f)
        self.assertTrue(sg.is_available())
        out = sg.sign_seed(b'\x27\x36\xb0\xc6\xc1\x1a\x55\x4f')
        self.assertEqual(len(out), 132)
        self.assertTrue(out.startswith(b'\x00\x00\x00\x20'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
