#!/usr/bin/env python3
"""The coding backup / verify / restore engine, against the FAKE car (fake_enet.py), which models the
VERIFIED HU_MGU coding protocol (coding DIDs read with 22 30xx and written with 2E 30xx, gated by
SecurityAccess):

    python3 installer/tests/test_coding_restore.py

What it proves (no car, no network):
  - backup reads the coding DIDs the unit exposes and writes a real SREC .ncd + a manifest
  - verify is read-only and spots a match, a difference and an unreadable DID
  - a dry run writes NOTHING to the car and needs no security key
  - restore REFUSES without a security-access key provider (the 27 02 signed token this tool cannot
    compute) and writes nothing - the .ncd stays restorable with Autel / E-Sys; WITH a key provider it
    runs the full verified apply sequence and the coding is back
  - restore refuses without the confirmation
  - the gates hold: a car whose CAFD versions or VIN differ is refused before any write; a unit that
    refuses the write (securityAccessDenied) is reported as FAILED, never as a silent success
Needs the `cryptography` package (the root tool imports it).
"""
import os
import subprocess
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SSHROOT = os.path.join(REPO, 'tools', 'idrive7-8-ssh-root')
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'installer'))
sys.path.insert(0, SSHROOT)

from fake_enet import FakeCar, DEFAULT_SVK   # noqa: E402
import coding_backup as cb               # noqa: E402

import importlib.util
HAVE_CRYPTO = importlib.util.find_spec('cryptography') is not None
VIN = 'WBA12345678901234'

# a security-access key provider for tests: the FakeCar accepts any 32-byte key (a real car checks a
# signed token). This stands in for the external auth path E-Sys / BimmerUtility / Autel hold.
def KEY(seed):
    return b'\x00' * 32


def quiet(_m):
    pass


def loopback_discovery():
    from mgu7 import discovery
    real = discovery.discover
    discovery.discover = lambda *a, **k: real(*a, broadcasts=['127.0.0.1'], **k)
    return real


@unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
class CodingEngine(unittest.TestCase):
    ALL_DIDS = ['0x3000', '0x3001', '0x3002', '0x3003', '0x3004', '0x3005']

    def setUp(self):
        self.out = tempfile.mkdtemp(prefix='coding-restore-')
        self.addCleanup(shutil.rmtree, self.out, True)
        from mgu7 import discovery
        self._real_discover = discovery.discover
        self.addCleanup(setattr, discovery, 'discover', self._real_discover)

    def backup(self, _car=None):
        loopback_discovery()
        snap = cb.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
        path = cb.write(snap, self.out, log=quiet)
        return cb.load_backup(path[:-4] + '.json')

    def test_backup_captures_coding_and_writes_a_real_ncd(self):
        with FakeCar(vin=VIN):
            bk = self.backup()
        self.assertTrue(bk['ncd_captured'])
        self.assertEqual(bk['ncd_protocol'], 'confirmed')
        self.assertEqual(sorted(bk['coding']['dids']), self.ALL_DIDS)
        folder = [n for n in os.listdir(self.out) if n.endswith('.ncd')][0]
        files = os.listdir(os.path.join(self.out, folder))
        self.assertEqual(len(files), 1)                       # one SREC file for HU_MGU's CAFD
        self.assertTrue(files[0].startswith('CAFD_') and files[0].endswith('.ncd'))
        # it parses back to exactly what was read
        import srec
        with open(os.path.join(self.out, folder, files[0]), encoding='ascii') as f:
            parsed = srec.parse_ncd(f.read())
        self.assertEqual(parsed['did_data'][0x3000], b'\x11\x22\x33')
        self.assertEqual(len(parsed['did_data']), 6)

    def test_restore_without_a_key_refuses_and_writes_nothing(self):
        # the 27 02 key is a signed token this tool cannot generate: restore must stop at SecurityAccess
        # having written nothing, and point the user at the .ncd + Autel / E-Sys
        with FakeCar(vin=VIN) as car:
            bk = self.backup()
            n = len(car.requests)
            with self.assertRaises(cb.CodingError) as e:
                cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True)   # no security_key
            msg = str(e.exception)
            self.assertIn('SecurityAccess', msg)
            self.assertIn('Autel', msg)
            self.assertNotIn(0x2E, {p[0] for _, p in car.requests[n:]}, 'no key -> no coding write')

    def test_verify_spots_match_difference_and_unreadable(self):
        with FakeCar(vin=VIN) as car:
            bk = self.backup()
            r = cb.verify(bk, gateway='127.0.0.1', log=quiet)
            self.assertEqual((r['same'], r['different'], r['unreadable']), (self.ALL_DIDS, [], []))
            self.assertEqual(r['cafd_missing'], [])
            car.coding_store[0x3000] = b'\x99\x99\x99\x99'     # coding changed on the car
            del car.coding_store[0x3002]                        # a gap must not hide subsequent DIDs
            r = cb.verify(bk, gateway='127.0.0.1', log=quiet)
            self.assertEqual(r['different'], ['0x3000'])
            self.assertEqual(r['same'], ['0x3001', '0x3003', '0x3004', '0x3005'])
            self.assertEqual(r['unreadable'], ['0x3002'])

    def test_verify_requires_the_exact_cafd_even_if_all_bytes_match(self):
        with FakeCar(vin=VIN) as car:
            bk = self.backup()
            request_start = len(car.requests)
            car.svk = [(kind, ident, major, minor, patch + (ident == 0xAB))
                       for kind, ident, major, minor, patch in DEFAULT_SVK]
            path = next(os.path.join(self.out, f) for f in os.listdir(self.out) if f.endswith('.json'))
            result = subprocess.run([sys.executable, cb.__file__, 'verify', '--backup', path,
                                     '--gateway', '127.0.0.1'], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('Expected CAFD missing or at a different version: CAFD_000000AB_012_034_056', result.stdout)
            self.assertIn('CAFD_000000AB_012_034_057', result.stdout)
            self.assertEqual(result.stdout.count('matches the backup'), len(bk['coding']['dids']))
            self.assertTrue({p[0] for _, p in car.requests[request_start:]} <= {0x22, 0x10})

    def test_dry_run_writes_nothing_and_needs_no_key(self):
        with FakeCar(vin=VIN) as car:
            bk = self.backup()
            before = dict(car.coding_store)
            n = len(car.requests)
            r = cb.restore(bk, gateway='127.0.0.1', log=quiet, dry_run=True)   # no key, no confirm needed
            self.assertEqual(r['written'], self.ALL_DIDS)
            self.assertTrue(r['cafd_matched_before'])
            self.assertNotIn('verified', r)
            self.assertEqual(car.coding_store, before)
            self.assertNotIn(0x2E, {p[0] for _, p in car.requests[n:]}, 'a dry run sent no write')

    def test_restore_refuses_without_confirmation(self):
        with FakeCar(vin=VIN) as car:
            bk = self.backup()
            n = len(car.requests)
            with self.assertRaises(cb.CodingError):
                cb.restore(bk, gateway='127.0.0.1', log=quiet, security_key=KEY)   # confirm missing
            self.assertNotIn(0x2E, {p[0] for _, p in car.requests[n:]}, 'a refused restore wrote nothing')

    def test_restore_with_key_round_trips(self):
        with FakeCar(vin=VIN) as car:
            bk = self.backup()
            original = dict(car.coding_store)
            car.coding_store[0x3000] = b'\x00\x00\x00\x00'      # a flash wiped the coding
            car.coding_store[0x3001] = b'\x00\x00'
            r = cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
            self.assertEqual(r['written'], self.ALL_DIDS)
            self.assertEqual(r['failed'], [])
            self.assertEqual(car.coding_store, original, 'the coding is back exactly as it was')
            self.assertEqual(car.security_ok, 1, 'SecurityAccess ran once before the writes')
            self.assertEqual(car.short_vin, VIN[-7:].encode('ascii'))   # short-VIN pairing written

    def test_restore_is_safe_on_the_wire(self):
        with FakeCar(vin=VIN) as car:
            bk = self.backup()
            n = len(car.requests)
            cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
            after = car.requests[n:]
            services = {p[0] for _, p in after}
            # the verified apply sequence: reads, session, security access, writes, finalise, reset, clear
            self.assertTrue(services <= {0x22, 0x10, 0x27, 0x2E, 0x31, 0x11, 0x14},
                            'restore sent %s' % sorted(hex(s) for s in services))
            for _dst, p in after:              # every write is a coding DID or the short-VIN pairing
                if p[0] == 0x2E:
                    did = p[1] << 8 | p[2]
                    self.assertTrue(0x3000 <= did <= 0x3FFF or did == 0x37FE, 'wrote to 0x%04X' % did)

    def test_no_coding_backup_restores_nothing(self):
        with FakeCar(vin=VIN):
            loopback_discovery()
            snap = cb.collect(gateway='127.0.0.1', vin=VIN, log=quiet, read_ncd=False)
            path = cb.write(snap, self.out, log=quiet)
            bk = cb.load_backup(path[:-4] + '.json')
        self.assertFalse(bk['ncd_captured'])
        with FakeCar(vin=VIN) as car:
            n = len(car.requests)
            with self.assertRaises(cb.CodingError):
                cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
            self.assertEqual(car.requests[n:], [], 'nothing captured -> the car is never touched')

    def test_a_unit_that_exposes_no_coding_still_backs_up(self):
        with FakeCar(vin=VIN, coding_store={}):
            loopback_discovery()
            snap = cb.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
        self.assertFalse(snap['ncd_captured'])
        self.assertIsNone(snap['coding'])
        self.assertEqual([c['version'] for c in snap['cafd']], ['000000AB', '000000AC'])

    def test_gate_refuses_a_different_unit(self):
        with FakeCar(vin=VIN):
            bk = self.backup()
        other_svk = [(1, 0x00000001, 1, 2, 3), (6, 0x00003F36, 30, 16, 6), (5, 0x000000FF, 1, 1, 1)]
        with FakeCar(vin=VIN, svk=other_svk) as car:
            n = len(car.requests)
            with self.assertRaises(cb.CodingError) as e:
                cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
            self.assertIn('do not match', str(e.exception))
            self.assertNotIn(0x2E, {p[0] for _, p in car.requests[n:]}, 'a mismatched unit is never written to')

    def test_gate_refuses_a_different_version_of_the_same_cafd(self):
        with FakeCar(vin=VIN) as car:
            backup = self.backup()
            car.svk = [(kind, ident, major, minor, patch + (ident == 0xAB))
                       for kind, ident, major, minor, patch in DEFAULT_SVK]
            before = len(car.requests)
            with self.assertRaisesRegex(cb.CodingError, 'CAFD_000000AB_012_034_057'):
                cb.restore(backup, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
            self.assertTrue({payload[0] for _, payload in car.requests[before:]} <= {0x22})

    def test_gate_refuses_a_different_vin(self):
        with FakeCar(vin=VIN):
            bk = self.backup()
        with FakeCar(vin='WBA99999999999999') as car:
            n = len(car.requests)
            with self.assertRaises(cb.CodingError) as e:
                cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
            self.assertIn('refusing', str(e.exception).lower())
            self.assertNotIn(0x2E, {p[0] for _, p in car.requests[n:]})

    def test_restore_proceeds_after_a_flash_wipes_the_cafd(self):
        # the real field case: a flash resets the CAFD id to the FFFFFFFF sentinel. Restore is exactly what
        # fixes that, so the CAFD gate must NOT refuse a wiped/default identifier (VIN still matches).
        with FakeCar(vin=VIN):
            bk = self.backup()
        flashed_svk = [(1, 0x00000001, 1, 2, 3), (6, 0x00003F36, 30, 16, 6), (5, 0xFFFFFFFF, 255, 255, 255)]
        lines = []
        with FakeCar(vin=VIN, svk=flashed_svk) as car:
            n = len(car.requests)
            r = cb.restore(bk, gateway='127.0.0.1', log=lines.append, confirm=True, security_key=KEY)
            self.assertEqual(r['failed'], [], 'a wiped CAFD is the post-flash state - restore must write')
            self.assertTrue(r['written'])
            self.assertIn(0x2E, {p[0] for _, p in car.requests[n:]}, 'the coding is actually written back')
            self.assertTrue(any('wiped' in l.lower() for l in lines))

    def test_restore_detects_the_cafd_did_NOT_come_back(self):
        # The crux the field hit: after a flash the CAFD (in the SVK, 22 F1 01) reads FFFFFFFF. Our restore
        # writes the netto coding DIDs (0x3000..), a DIFFERENT region. If the car's finalise does not
        # re-derive the CAFD (the realistic default), every 2E can succeed yet the CAFD stays default - the
        # unit is NOT fully coded and still needs FA coding. Restore must DETECT this, not call it success.
        with FakeCar(vin=VIN):
            bk = self.backup()
        flashed_svk = [(1, 0x00000001, 1, 2, 3), (6, 0x00003F36, 30, 16, 6), (5, 0xFFFFFFFF, 255, 255, 255)]
        lines = []
        with FakeCar(vin=VIN, svk=flashed_svk) as car:   # no rederive_cafd: finalise leaves the SVK alone
            r = cb.restore(bk, gateway='127.0.0.1', log=lines.append, confirm=True, security_key=KEY)
            self.assertEqual(r['failed'], [], 'the netto values are still written')
            self.assertTrue(r['written'])
            self.assertIs(r['cafd_restored'], False, 'the CAFD did not come back - restore must say so')
            self.assertEqual(r['cafd_after'], ['FFFFFFFF'])
            self.assertTrue(any('Expected CAFD missing or at a different version' in line for line in lines))

    def test_acknowledged_write_requires_matching_readback(self):
        with FakeCar(vin=VIN, coding_write='lie') as car:
            backup = self.backup()
            car.coding_store[0x3000] = b'changed'
            result = cb.restore(backup, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
        self.assertIn('0x3000', result['written'])
        self.assertEqual([block['did'] for block in result['failed']], ['0x3000'])

    def test_restore_confirms_the_cafd_when_finalise_reestablishes_it(self):
        # A car whose finalise DOES re-derive the CAFD from the netto store: after the write the SVK reads
        # the real CAFD again, so the pre-reset read-back confirms recovery.
        with FakeCar(vin=VIN):
            bk = self.backup()
        flashed_svk = [(1, 0x00000001, 1, 2, 3), (6, 0x00003F36, 30, 16, 6), (5, 0xFFFFFFFF, 255, 255, 255)]
        lines = []
        with FakeCar(vin=VIN, svk=flashed_svk, rederive_cafd=DEFAULT_SVK) as car:
            r = cb.restore(bk, gateway='127.0.0.1', log=lines.append, confirm=True, security_key=KEY)
            self.assertEqual(r['failed'], [])
            self.assertIs(r['cafd_restored'], True, 'the CAFD is back in the SVK')
            self.assertIn('000000AB', r['cafd_after'])
            self.assertTrue(any('matched before reset' in line for line in lines))

    def test_restore_is_incomplete_when_only_the_cafd_id_returns(self):
        with FakeCar(vin=VIN) as car:
            backup = self.backup()
            car.rederive_cafd = [(kind, ident, major, minor, patch + (ident == 0xAB))
                                 for kind, ident, major, minor, patch in DEFAULT_SVK]
            result = cb.restore(backup, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
        self.assertEqual(result['failed'], [])
        self.assertIn('000000AB', result['cafd_after'])
        self.assertFalse(result['cafd_restored'])
        self.assertEqual(result['cafd_missing'], ['CAFD_000000AB_012_034_056'])

    def test_a_refused_write_is_reported_not_hidden(self):
        with FakeCar(vin=VIN, coding_write=False) as car:
            bk = self.backup()
            r = cb.restore(bk, gateway='127.0.0.1', log=quiet, confirm=True, security_key=KEY)
            self.assertEqual(r['written'], [])
            self.assertEqual(len(r['failed']), 6)
            self.assertTrue(all('NRC 0x33' in f['why'] for f in r['failed']))
            self.assertEqual(car.security_ok, 1, 'it did reach SecurityAccess, then the writes were refused')


@unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
class CodingCli(unittest.TestCase):
    """coding_backup.py restore/verify as a subprocess (the installer runs it this way). The CLI has no
    security-key provider, so a real write is always refused there - the backup .ncd is the deliverable."""

    def setUp(self):
        self.out = tempfile.mkdtemp(prefix='coding-cli-')
        self.addCleanup(shutil.rmtree, self.out, True)

    def run_cli(self, *args, **kw):
        env = dict(os.environ, PYTHONPATH=SSHROOT)
        return subprocess.run([sys.executable, os.path.join(REPO, 'installer', 'coding_backup.py')] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                              timeout=90, env=env, **kw)

    def _backup_path(self):
        return os.path.join(self.out, [n for n in os.listdir(self.out)
                                       if n.startswith('coding-backup-') and n.endswith('.json')][0])

    def test_backup_then_restore_without_key_is_refused(self):
        from mgu7 import discovery
        real = discovery.discover
        self.addCleanup(setattr, discovery, 'discover', real)
        with FakeCar(vin=VIN):
            r = self.run_cli('backup', '--out', self.out, '--gateway', '127.0.0.1', '--vin', VIN)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            path = self._backup_path()
            # restore with the confirmation but no key provider (the CLI has none): exit 2, points to Autel
            r = self.run_cli('restore', '--backup', path, '--gateway', '127.0.0.1', '--confirm-restore')
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn('Autel', r.stdout + r.stderr)

    def test_restore_needs_confirm_and_dry_run_writes_nothing(self):
        from mgu7 import discovery
        real = discovery.discover
        self.addCleanup(setattr, discovery, 'discover', real)
        with FakeCar(vin=VIN):
            r = self.run_cli('backup', '--out', self.out, '--gateway', '127.0.0.1', '--vin', VIN)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            path = self._backup_path()
            # no --confirm-restore: exit 2, 'without confirmation'
            r = self.run_cli('restore', '--backup', path, '--gateway', '127.0.0.1')
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn('without confirmation', r.stdout + r.stderr)
            # dry run: exit 0, writes nothing (needs no key)
            r = self.run_cli('restore', '--backup', path, '--gateway', '127.0.0.1', '--dry-run')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('nothing was written', r.stdout)
            self.assertIn('all expected CAFD versions match', r.stdout)

    def test_dry_run_flags_unassigned_cafd_even_when_vin_matches(self):
        with FakeCar(vin=VIN) as car:
            backup = self.run_cli('backup', '--out', self.out, '--gateway', '127.0.0.1', '--vin', VIN)
            self.assertEqual(backup.returncode, 0, backup.stdout + backup.stderr)
            for records in ([(5, 0xFFFFFFFF, 255, 255, 255)], []):
                with self.subTest(records=records):
                    car.svk = [r for r in DEFAULT_SVK if r[0] != 5] + records
                    before = len(car.requests)
                    result = self.run_cli('restore', '--backup', self._backup_path(),
                                          '--gateway', '127.0.0.1', '--dry-run')
                    self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
                    self.assertIn('CAFD_000000AB_012_034_056', result.stdout)
                    self.assertIn('Dry run incomplete', result.stdout)
                    self.assertNotIn('Backup matches this car', result.stdout)
                    self.assertNotIn('would write', result.stdout)
                    self.assertTrue({p[0] for _, p in car.requests[before:]} <= {0x22})


if __name__ == '__main__':
    unittest.main(verbosity=2)
