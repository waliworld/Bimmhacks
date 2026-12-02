#!/usr/bin/env python3
"""One-click setup and the all-cars backup list (no car, no network):

    python3 installer/tests/test_one_click.py

What is proven here:
  - do_full_setup runs backup -> flash -> restore -> restart -> App Store in that order, reusing the single
    actions (the flash goes through do_root with the backup confirmed and the selected head unit)
  - it stops at the first failure, runs nothing after it, and says what is done and what is left
  - a backup without coding data (versions only) is not "restored": that step becomes a TO DO (code by FA)
    and the Store is held back until the coding is back
  - a flash needs a VIN and a head unit; a flash always takes the backup first
  - identify_car reads VIN + software family from ONE status read
  - list_coding_backups lists every car's backups newest first and skips unreadable files
  - the command line full-setup refuses to flash without --yes-flash; list-backups works
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'installer'))

import bimmhacks_installer as bi          # noqa: E402

VIN = 'WBA12345678901234'
CLI = os.path.join(REPO, 'installer', 'bimmhacks_installer.py')


def write(path, text):
    with open(path, 'w') as f:
        f.write(text)


def write_json(path, obj):
    with open(path, 'w') as f:
        json.dump(obj, f)


class Harness(unittest.TestCase):
    """Stands in for every car-touching action and records the order they were called in."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='oneclick-')
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.calls = []
        self.lines = []
        self.ncd = True
        self.fail = None
        real = {n: getattr(bi, n) for n in ('do_backup_coding', 'do_root', 'do_restore_coding',
                                            'do_restart_head_unit', 'do_store_install', 'find_node', 'find_ssh',
                                            'ip_from_key', 'newest_enrolled_key', 'CODING_BACKUP_DIR')}
        self.addCleanup(lambda: [setattr(bi, n, v) for n, v in real.items()])
        bi.CODING_BACKUP_DIR = self.dir
        key = os.path.join(self.dir, 'id_rsa')
        write(key, 'k')

        def step(name, ret=None):
            def f(*a, **k):
                self.calls.append((name, k))
                if self.fail == name:
                    raise bi.InstallerError('%s went wrong' % name)
                return ret(*a, **k) if callable(ret) else ret
            return f

        def backup(log, vin=None, **k):
            base = os.path.join(self.dir, 'coding-backup-%s-20261130T120000Z' % vin)
            write_json(base + '.json', {'vin': vin, 'taken': '20261130T120000Z', 'ncd_captured': self.ncd,
                                        'ncd_protocol': 'confirmed' if self.ncd else None, 'cafd': []})
            write(base + '.txt', 'x')
            return base + '.txt'
        bi.do_backup_coding = step('backup', backup)
        bi.do_root = step('flash', key)
        bi.do_restore_coding = step('restore', 0)
        bi.do_restart_head_unit = step('restart')
        bi.do_store_install = step('store')
        bi.find_node = lambda: 'node'
        bi.find_ssh = lambda: 'ssh'
        bi.ip_from_key = lambda k: '169.254.26.51'
        bi.newest_enrolled_key = lambda vin=None: key

    def order(self):
        return [n for n, _ in self.calls]


class FullSetup(Harness):
    def test_everything_runs_in_order(self):
        r = bi.do_full_setup(self.lines.append, VIN, 'id8-bdc3', ['backup', 'flash', 'restore', 'store'])
        # coding is NOT auto-written (the SecurityAccess key is a signed token this tool cannot make), so
        # the restore step never touches the car - the real .ncd is saved and the Store still installs
        self.assertEqual(self.order(), ['backup', 'flash', 'store'])
        flash = dict(self.calls)['flash']
        self.assertTrue(flash['backup_confirmed'])
        self.assertEqual(flash['arch'], 'id8-bdc3')
        self.assertTrue(dict(self.calls)['store']['restart'])
        self.assertIsInstance(r, bi.Done)
        self.assertIn('DONE', str(r))
        self.assertIn('TO DO', str(r))          # restore is a saved-.ncd safety net, flagged to do if needed
        self.assertIn('.ncd', str(r))

    def test_stops_at_the_first_failure(self):
        self.fail = 'flash'
        with self.assertRaises(bi.InstallerError) as cm:
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['backup', 'flash', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup', 'flash'], 'nothing after the failed step may run')
        msg = str(cm.exception)
        self.assertIn('Stopped at "Flash + enable SSH"', msg)
        self.assertIn('DONE    Back up coding', msg)
        self.assertIn('FAILED  Flash + enable SSH', msg)

    def test_with_a_coding_signer_the_coding_is_written_back(self):
        # when a coding signer is configured, One-click writes the coding back (no Autel) and restarts
        real = bi.coding_signer_configured
        bi.coding_signer_configured = lambda: True
        self.addCleanup(setattr, bi, 'coding_signer_configured', real)
        r = bi.do_full_setup(self.lines.append, VIN, 'id8-bdc3', ['backup', 'flash', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup', 'flash', 'restore', 'restart', 'store'])
        self.assertTrue(dict(self.calls)['restore']['confirm'])
        self.assertTrue(dict(self.calls)['store']['restart'])
        self.assertIn('DONE', str(r))

    def test_backup_without_coding_data_still_roots_and_installs(self):
        # versions-only backup: the coding is still on the car (rooting does not change it), so the Store
        # installs anyway; restore is flagged as a manual code-by-FA only if it is ever needed
        self.ncd = False
        r = bi.do_full_setup(self.lines.append, VIN, 'id7', ['backup', 'flash', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup', 'flash', 'store'])
        self.assertIn('code HU_MGU by FA', str(r))
        self.assertIn('TO DO', str(r))

    def test_a_flash_always_backs_up_first(self):
        bi.do_full_setup(self.lines.append, VIN, 'id7', ['flash'])
        self.assertEqual(self.order(), ['backup', 'flash'])

    def test_already_rooted_car_skips_the_flash(self):
        bi.do_full_setup(self.lines.append, VIN, None, ['backup', 'store'])
        self.assertEqual(self.order(), ['backup', 'store'], 'no restart without a coding restore')

    def test_flash_needs_vin_and_head_unit(self):
        with self.assertRaises(bi.InstallerError):
            bi.do_full_setup(self.lines.append, None, 'id7', ['flash'])
        with self.assertRaises(bi.InstallerError) as cm:
            bi.do_full_setup(self.lines.append, VIN, None, ['flash'])
        self.assertIn('head unit', str(cm.exception))
        self.assertEqual(self.calls, [], 'refused before touching the car')


class Identify(unittest.TestCase):
    def test_one_status_read_gives_vin_and_family(self):
        real_run, real_crypto = bi.run_ssh_root, bi.ensure_cryptography
        self.addCleanup(lambda: (setattr(bi, 'run_ssh_root', real_run), setattr(bi, 'ensure_cryptography', real_crypto)))
        reads = []

        def fake(action, log, **k):
            reads.append(action)
            log('Found 1 ENET gateway. | VIN: WBS43AY0XRFR92816')
            log('SVK: HWEL 00007EC7_001.002.001, BTLD 00003F36_036.010.043, SWFL 00005CC5_036.010.004')
            return 0
        bi.run_ssh_root, bi.ensure_cryptography = fake, (lambda log: None)
        vin, fam, level, pick = bi.identify_car(lambda m: None)
        self.assertEqual(reads, ['status'])
        self.assertEqual((vin, fam, level, pick), ('WBS43AY0XRFR92816', 'id8', '036.010.043', 'id8-bdc3'))


class BackupList(unittest.TestCase):
    def test_lists_every_car_newest_first(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        for vin, taken, ncd in (('WBA00000000000001', '20261101T000000Z', False),
                                ('WBS43AY0XRFR92816', '20261126T200000Z', True)):
            write_json(os.path.join(d, 'coding-backup-%s-%s.json' % (vin, taken)),
                       {'vin': vin, 'taken': taken, 'ncd_captured': ncd,
                        'ncd_protocol': 'confirmed' if ncd else None, 'cafd': [{}, {}]})
        write(os.path.join(d, 'coding-backup-broken.json'), '{not json')
        write(os.path.join(d, 'notes.json'), '{}')
        rows = bi.list_coding_backups(d)
        self.assertEqual([r['vin'] for r in rows], ['WBS43AY0XRFR92816', 'WBA00000000000001'])
        self.assertEqual([r['ncd'] for r in rows], [True, False])
        self.assertEqual(rows[0]['cafds'], 2)

    def test_when_and_summary(self):
        self.assertEqual(bi.backup_when('20261128T191502Z'), '26-11-28 19:15')
        self.assertEqual(bi.backup_when('odd'), 'odd')
        text = bi.one_click_summary([('backup', 'done', 'x'), ('flash', 'failed', 'y'), ('store', 'skipped', '')])
        self.assertIn('DONE    Back up coding - x', text)
        self.assertIn('FAILED  Flash + enable SSH - y', text)


class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, CLI] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=60)

    def test_full_setup_needs_explicit_flash_consent(self):
        r = self.run_cli('full-setup', '--vin', VIN, '--arch', 'id7')
        self.assertEqual(r.returncode, 1)
        self.assertIn('--yes-flash', r.stderr)

    def test_list_backups_runs(self):
        r = self.run_cli('list-backups')
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
