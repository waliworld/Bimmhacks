#!/usr/bin/env python3
"""One-click setup and the all-cars backup list (no car, no network):

    python3 installer/tests/test_one_click.py

What is proven here:
  - do_full_setup runs backup -> flash -> restore -> restart -> App Store in that order, reusing the single
    actions (the flash goes through do_root with the backup confirmed and the selected head unit)
  - it stops at the first failure, runs nothing after it, and says what is done and what is left
  - missing, versions-only, wrong-VIN and corrupt coding backups stop the run before a flash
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
from pathlib import Path
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'installer'))

import bimmhacks_installer as bi          # noqa: E402
import coding_backup as cb              # noqa: E402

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
        env = patch.dict(os.environ, {key: os.path.join(self.dir, key) for key in (
            'BIMMHACKS_CODING_SIGNER', 'BIMMHACKS_CODING_TOOL', 'BIMMHACKS_MGU_SIGN_KEY')})
        env.start()
        self.addCleanup(env.stop)
        self.calls = []
        self.lines = []
        self.ncd = True
        self.snapshot_vin = VIN
        self.corrupt = False
        self.failed_step = None
        real = {n: getattr(bi, n) for n in ('do_backup_coding', 'do_root', 'do_restore_coding', 'do_verify_coding',
                                            'do_restart_head_unit', 'do_store_install', 'find_node', 'find_ssh',
                                            'ip_from_key', 'newest_enrolled_key', 'CODING_BACKUP_DIR')}
        self.addCleanup(lambda: [setattr(bi, n, v) for n, v in real.items()])
        bi.CODING_BACKUP_DIR = self.dir
        key = os.path.join(self.dir, 'id_rsa')
        write(key, 'k')

        def step(name, ret=None):
            def f(*a, **k):
                self.calls.append((name, k))
                if self.failed_step == name:
                    raise bi.InstallerError('%s went wrong' % name)
                return ret(*a, **k) if callable(ret) else ret
            return f

        def backup(log, vin=None, **k):
            snap = {'schema': cb.SCHEMA, 'vin': self.snapshot_vin, 'taken': '20261130T120000Z',
                    'ncd_captured': self.ncd, 'ncd_protocol': 'confirmed' if self.ncd else None,
                    'cafd': [{'version': '000000AB', 'trip': '001.002.003'}],
                    'coding': {'cafd': '000000AB', 'version': '001.002.003', 'dids': {'0x3000': 'abcd'}}
                    if self.ncd else None}
            path = cb.write(snap, self.dir, log=log)
            if self.corrupt:
                manifest = path[:-4] + '.json'
                write(cb.ncd_files(manifest)[0], 'truncated')
            return path
        bi.do_backup_coding = step('backup', backup)
        bi.do_root = step('flash', key)
        bi.do_restore_coding = step('restore', 0)
        bi.do_restart_head_unit = step('restart')
        bi.do_verify_coding = step('verify', True)
        bi.do_store_install = step('store')
        bi.find_node = lambda: 'node'
        bi.find_ssh = lambda: 'ssh'
        bi.ip_from_key = lambda k: '169.254.26.51'
        bi.newest_enrolled_key = lambda vin=None, strict=False: key

    def order(self):
        return [n for n, _ in self.calls]


class FullSetup(Harness):
    def original(self):
        path = bi.do_backup_coding(self.lines.append, vin=VIN)[:-4] + '.json'
        self.calls.clear()
        return path

    @patch.object(bi, 'coding_signer_configured', return_value=True)
    def test_recovery_uses_selected_original_not_newest_capture(self, _signer):
        original = self.original()
        before = Path(original).read_bytes()
        with patch.object(bi, 'do_restore_coding', return_value=0) as restore, \
                patch.object(bi, 'do_verify_coding', return_value=True) as verify:
            result = bi.do_full_setup(self.lines.append, VIN, 'id7', ['restore', 'store'], original_backup=original)
        self.assertNotIsInstance(result, bi.NeedsAttention)
        self.assertEqual(restore.call_args[0][1], original)
        self.assertEqual(verify.call_args[0][1], original)
        self.assertEqual(Path(original).read_bytes(), before)
        self.assertEqual(len(bi.list_coding_backups()), 2)

    @patch.object(bi, 'coding_signer_configured', return_value=True)
    def test_no_implicit_recovery_from_new_snapshot(self, _signer):
        self.original()
        result = bi.do_full_setup(self.lines.append, VIN, 'id7', ['restore', 'store'])
        self.assertIsInstance(result, bi.NeedsAttention)
        self.assertIn('Select the original', result)
        self.assertEqual(self.order(), ['backup'])

    def test_wrong_original_vin_stops_before_capture(self):
        with self.assertRaisesRegex(bi.InstallerError, 'backup VIN'):
            bi.do_full_setup(self.lines.append, 'WBA00000000000001', 'id7', ['restore'],
                             original_backup=self.original())
        self.assertEqual(self.order(), [])

    @patch.object(bi, 'coding_signer_configured', return_value=True)
    def test_corrupt_new_capture_blocks_restore_even_without_flash(self, _signer):
        original = self.original()
        self.corrupt = True
        with self.assertRaisesRegex(bi.InstallerError, 'No intact'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['restore'], original_backup=original)
        self.assertEqual(self.order(), ['backup'])

    def test_mismatched_current_cafd_prevents_external_restore(self):
        original = self.original()
        saved = cb.load_backup(original)
        saved['cafd'][0]['trip'] = saved['coding']['version'] = '001.002.004'
        different = cb.write(saved, self.dir, log=self.lines.append)[:-4] + '.json'
        with patch.object(bi, 'coding_mode', return_value='external'), \
                patch.object(bi, 'do_restore_coding_external') as restore, \
                self.assertRaisesRegex(bi.InstallerError, 'current CAFD versions differ'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['restore'], original_backup=different)
        restore.assert_not_called()

    def test_snapshot_only_blocks_store_even_without_flash(self):
        self.ncd = False
        with self.assertRaisesRegex(bi.InstallerError, 'no usable'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['store'])
        self.assertEqual(self.order(), ['backup'])

    @patch.object(bi, 'coding_signer_configured', return_value=True)
    def test_modified_original_after_restart_is_never_passed_as_verified(self, _signer):
        original = self.original()
        def change(*args, **kwargs):
            data = cb.load_backup(original)
            data['taken'] = '20261130T160000Z'
            write_json(original, data)
        with patch.object(bi, 'do_restart_head_unit', side_effect=change), \
                self.assertRaisesRegex(bi.InstallerError, 'original backup changed'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['restore', 'store'], original_backup=original)
        self.assertEqual(self.order(), ['backup', 'restore'])

    def test_external_tool_can_only_change_its_copies(self):
        original = self.original()
        def change(folder, **kwargs):
            self.assertNotEqual(kwargs['backup_json'], original)
            Path(kwargs['backup_json']).write_bytes(b'overwritten')
            next(Path(folder).glob('*.ncd')).unlink()
        with patch('coding_external.restore', side_effect=change):
            bi.do_restore_coding_external(self.lines.append, original, vin=VIN)
        self.assertEqual(cb.check_flash_backup(original, VIN), 'confirmed')

    def test_external_capture_keeps_original_manifest(self):
        self.ncd = False
        original = self.original()
        before = Path(original).read_bytes()
        def capture(**kwargs):
            Path(kwargs['ncd_out']).write_bytes(cb.srec.write_ncd('000000AB', (1, 2, 3), {0x3000: b'ab'}).encode())
        with patch('coding_external.backup', side_effect=capture):
            saved = bi.do_backup_coding_external(self.lines.append, original, vin=VIN)
        self.assertNotEqual(original, saved)
        self.assertEqual(Path(original).read_bytes(), before)
        self.assertEqual(cb.check_flash_backup(saved, VIN), 'external')
        ncd = Path(cb.ncd_files(saved)[0])
        ncd.write_bytes(cb.srec.write_ncd('000000AB', (1, 2, 3), {0x3000: b'different'}).encode())
        with self.assertRaisesRegex(cb.CodingError, 'changed since capture'):
            cb.check_flash_backup(saved, VIN)
        legacy = cb.load_backup(saved)
        del legacy['ncd_sha256']
        write_json(saved, legacy)
        ncd.write_bytes(b'\n'.join(ncd.read_bytes().splitlines()[:-1]))
        with self.assertRaisesRegex(cb.CodingError, 'No intact'):
            cb.check_flash_backup(saved, VIN)

    def assert_backup_only(self):
        with self.assertRaisesRegex(bi.InstallerError, 'Automatic restore is unavailable'):
            bi.do_full_setup(self.lines.append, VIN, 'id8-bdc3', ['flash', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup'])
        self.assertTrue(cb.ncd_files(bi.latest_coding_backup(vin=VIN)))

    def test_unavailable_automatic_restore_leaves_the_car_untouched(self):
        self.assert_backup_only()

    def test_local_file_and_bundled_examples_do_not_enable_automatic_restore(self):
        write_json(os.environ['BIMMHACKS_MGU_SIGN_KEY'], {'type': 'bench'})
        self.assertFalse(bi.coding_write_ready())
        for key, value in [('BIMMHACKS_CODING_SIGNER', {'command': [sys.executable,
                            os.path.join(bi.HERE, 'signer', 'mgu-sign')]}),
                           ('BIMMHACKS_CODING_TOOL', {'restore': {'command': [sys.executable,
                            os.path.join(bi.HERE, 'external', 'mgu-code-tool')]}})]:
            write_json(os.environ[key], dict(value, type='command'))
            self.assertFalse(bi.coding_write_ready())
        self.assert_backup_only()

    def test_missing_command_is_refused_without_running_it(self):
        write_json(os.environ['BIMMHACKS_CODING_SIGNER'],
                   {'type': 'command', 'command': [os.path.join(self.dir, 'missing')]})
        self.assertFalse(bi.coding_write_ready())

    @patch.object(bi, 'coding_signer_configured', return_value=True)
    def test_missing_external_command_does_not_change_the_restore_method(self, _signer):
        write_json(os.environ['BIMMHACKS_CODING_TOOL'],
                   {'type': 'command', 'restore': {'command': [os.path.join(self.dir, 'missing')]}})
        self.assert_backup_only()

    def test_store_is_held_when_restore_is_explicitly_omitted(self):
        r = bi.do_full_setup(self.lines.append, VIN, 'id8-bdc3', ['backup', 'flash', 'store'])
        self.assertEqual(self.order(), ['backup', 'flash'], 'the Store is not installed until coding is restored')
        flash = dict(self.calls)['flash']
        self.assertTrue(flash['backup_confirmed'])
        self.assertEqual(flash['arch'], 'id8-bdc3')
        self.assertIsInstance(r, bi.NeedsAttention)
        self.assertIn('DONE', str(r))
        self.assertIn('TO DO', str(r))          # restore is a saved-.ncd safety net; the Store waits on it
        self.assertIn('coding not restored yet', str(r))

    @patch.object(bi, 'coding_signer_configured', return_value=True)
    def test_pre_reset_match_keeps_verification_pending_without_store(self, _signer):
        result = bi.do_full_setup(self.lines.append, VIN, 'id7', ['backup', 'restore'], original_backup=self.original())
        self.assertEqual(self.order(), ['backup', 'restore'])
        self.assertIsInstance(result, bi.NeedsAttention)
        self.assertIn('Run Verify coding', result)
        self.assertNotIn('DONE    Restore coding', result)

    @patch.object(bi, 'coding_signer_configured', return_value=True)
    def test_missing_restore_result_does_not_count_as_success(self, _signer):
        bi.do_restore_coding = lambda *args, **kwargs: None
        with self.assertRaisesRegex(bi.InstallerError, 'no confirmed result'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['backup', 'restore', 'store'], original_backup=self.original())
        self.assertNotIn('store', self.order())

    def test_stops_at_the_first_failure(self):
        self.failed_step = 'flash'
        with self.assertRaises(bi.InstallerError) as cm:
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['backup', 'flash', 'store'])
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
        self.assertEqual(self.order(), ['backup', 'flash', 'restore', 'restart', 'verify', 'store'])
        self.assertTrue(dict(self.calls)['restore']['confirm'])
        self.assertTrue(dict(self.calls)['store']['restart'])
        self.assertIn('verified after restart', r)
        self.assertNotIsInstance(r, bi.NeedsAttention)

    def test_store_is_held_when_coding_does_not_persist_after_restart(self):
        real_signer, real_verify = bi.coding_signer_configured, bi.do_verify_coding
        self.addCleanup(setattr, bi, 'coding_signer_configured', real_signer)
        bi.coding_signer_configured = lambda: True

        def verify(*args, **kwargs):
            real_verify(*args, **kwargs)
            return False

        bi.do_verify_coding = verify
        with self.assertRaisesRegex(bi.InstallerError, 'Coding recovery could not be verified after restart'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['flash', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup', 'flash', 'restore', 'restart', 'verify'])

    def test_store_is_held_when_the_signer_writes_values_but_the_cafd_does_not_return(self):
        # a signer IS configured and writes the coding VALUES, but the CAFD identifier does not come back
        # (do_restore_coding returns 3). The unit is not fully coded, so the Store must be HELD - and the
        # restore step is marked partial (not 'done'), so no restart and no Store install happen.
        real = bi.coding_signer_configured
        bi.coding_signer_configured = lambda: True
        self.addCleanup(setattr, bi, 'coding_signer_configured', real)

        def rc3(*a, **k):
            self.calls.append(('restore', k))
            return 3
        bi.do_restore_coding = rc3
        r = bi.do_full_setup(self.lines.append, VIN, 'id8-bdc3', ['backup', 'flash', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup', 'flash', 'restore'],
                         'the CAFD did not return -> no restart, no Store')
        self.assertIn('CAFD', str(r))
        self.assertIn('could not be confirmed', str(r))
        self.assertTrue(any('by FA' in line for line in self.lines))
        self.assertIn('TO DO', str(r))

    def test_snapshot_only_does_not_report_a_completed_backup(self):
        self.ncd = False
        result = bi.do_full_setup(self.lines.append, VIN, None, ['backup'])
        self.assertIsInstance(result, bi.NeedsAttention)
        self.assertIn('Snapshot only', result)
        self.assertEqual(self.order(), ['backup'])

    def test_flash_stops_when_there_is_no_coding_data_to_restore(self):
        self.ncd = False
        with self.assertRaisesRegex(bi.InstallerError, r'no usable \.ncd'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['backup', 'flash', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup'])

    def test_flash_stops_on_a_corrupt_ncd(self):
        self.corrupt = True
        with self.assertRaisesRegex(bi.InstallerError, r'No intact \.ncd'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['flash'])
        self.assertEqual(self.order(), ['backup'])

    def test_flash_stops_when_the_backup_vin_differs(self):
        self.snapshot_vin = 'WBA00000000000001'
        with self.assertRaisesRegex(bi.InstallerError, r'backup VIN could not be confirmed'):
            bi.do_full_setup(self.lines.append, VIN, 'id7', ['flash'])
        self.assertEqual(self.order(), ['backup'])

    def test_a_flash_always_backs_up_first(self):
        bi.do_full_setup(self.lines.append, VIN, 'id7', ['flash'])
        self.assertEqual(self.order(), ['backup', 'flash'])

    def test_already_rooted_car_skips_the_flash(self):
        bi.do_full_setup(self.lines.append, VIN, None, ['backup', 'store'])
        self.assertEqual(self.order(), ['backup', 'store'], 'no restart without a coding restore')

    def test_store_waits_for_requested_restore_even_without_a_flash(self):
        result = bi.do_full_setup(self.lines.append, VIN, None, ['backup', 'restore', 'store'])
        self.assertEqual(self.order(), ['backup'])
        self.assertIn('coding not restored yet', str(result))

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
            cb.write({'schema': cb.SCHEMA, 'vin': vin, 'taken': taken, 'ncd_captured': ncd,
                      'ncd_protocol': 'confirmed' if ncd else None,
                      'cafd': [{'version': '000000AB', 'trip': '001.002.003'}],
                      'coding': {'cafd': '000000AB', 'version': '001.002.003', 'dids': {'0x3000': 'abcd'}}
                      if ncd else None}, d, log=lambda _: None)
        write(os.path.join(d, 'coding-backup-broken.json'), '{not json')
        write(os.path.join(d, 'coding-backup-array.json'), '[]')
        write(os.path.join(d, 'notes.json'), '{}')
        rows = bi.list_coding_backups(d)
        self.assertEqual([r['vin'] for r in rows], ['WBS43AY0XRFR92816', 'WBA00000000000001'])
        self.assertEqual([r['ncd'] for r in rows], [True, False])
        self.assertEqual(rows[0]['cafds'], 1)
        self.assertEqual(bi.latest_coding_backup(d), rows[0]['path'])
        self.assertIsNone(bi.latest_coding_backup(d, '0000001'))

        path = rows[0]['path']
        self.assertEqual(bi.saved_backup_status(path, VIN), 'Check VIN')
        ncd_file = cb.ncd_files(path)[0]
        write(ncd_file, 'truncated')
        self.assertEqual(bi.list_coding_backups(d)[0]['data'], 'Check NCD')
        os.remove(ncd_file)
        self.assertFalse(bi.list_coding_backups(d)[0]['ncd'])

    def test_metadata_is_not_proof_of_an_export(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'coding-backup-old.json')
            b = {'vin': VIN, 'taken': '20261128T191502Z', 'ncd_captured': True,
                 'ncd_protocol': 'confirmed', 'cafd': []}
            for protocol in ('external', 'confirmed'):
                write_json(path, dict(b, ncd_protocol=protocol))
                row, = bi.list_coding_backups(d)
                self.assertEqual(row['data'], 'Check NCD')
                self.assertFalse(row['ncd'])
            write_json(path, dict(b, coding={'dids': {}}, ncd_captured=False))
            self.assertEqual(bi.list_coding_backups(d)[0]['data'], 'JSON only')

    def test_preflight_reports_failures_and_missing_files(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bi, '_run_coding') as run:
            lines = ['Read-only coding backup written to: ' + d]
            for result in ((0, []), (0, lines), (1, lines)):
                run.return_value = result
                with self.assertRaises(bi.InstallerError):
                    bi.do_preflight_backup(lambda _: None, out_dir=d)
            for name in ('backup.json', 'coding_MGU.txt', 'RESTORE.txt'):
                write(os.path.join(d, name), 'test')
            with self.assertRaisesRegex(bi.InstallerError, 'did not verify'):
                bi.do_preflight_backup(lambda _: None, out_dir=d)
            run.return_value = (0, lines)
            self.assertEqual(bi.do_preflight_backup(lambda _: None, out_dir=d), d)

    def test_config_must_be_an_object(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bi, 'CONFIG', os.path.join(d, 'cfg')):
            write(bi.CONFIG, '[]')
            self.assertEqual(bi.load_config(), {})

    def test_when_and_summary(self):
        self.assertEqual(bi.backup_when('20261128T191502Z'), '26-11-28 19:15')
        self.assertEqual(bi.backup_when('odd'), 'odd')
        text = bi.one_click_summary([('backup', 'done', 'x'), ('flash', 'failed', 'y'), ('store', 'skipped', '')])
        self.assertIn('DONE    Back up coding - x', text)
        self.assertIn('FAILED  Flash + enable SSH - y', text)


class EnrolledKeyPerCar(unittest.TestCase):
    """newest_enrolled_key must give THIS car's key - never silently reuse another car's (the 'installed
    to the last car' bug). strict=True returns None when the VIN has no key of its own."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='enroll-')
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self._real = bi.SSHROOT_ENROLL
        bi.SSHROOT_ENROLL = self.d
        self.addCleanup(lambda: setattr(bi, 'SSHROOT_ENROLL', self._real))

    def enroll(self, vin):
        d = os.path.join(self.d, vin)
        os.makedirs(d, exist_ok=True)
        write(os.path.join(d, 'id_rsa'), 'k-%s' % vin)
        return os.path.join(d, 'id_rsa')

    def test_prefers_the_cars_own_key(self):
        k1 = self.enroll('WBA00000000000001')
        import time
        time.sleep(0.01)
        k2 = self.enroll('WBS43AY0XRFR92816')          # newer
        self.assertEqual(bi.newest_enrolled_key('WBA00000000000001'), k1)
        self.assertEqual(bi.newest_enrolled_key('WBS43AY0XRFR92816'), k2)

    def test_strict_does_not_reuse_another_cars_key(self):
        self.enroll('WBA00000000000001')
        # a car with no enrollment of its own: strict returns None (never another car's key); the lenient
        # default still falls back for convenience
        self.assertIsNone(bi.newest_enrolled_key('WBS99999999999999', strict=True))
        self.assertIsNotNone(bi.newest_enrolled_key('WBS99999999999999', strict=False))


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

    def test_direct_restore_refuses_an_incomplete_export_without_vehicle_access(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(bi, '_run_coding') as run:
            source = os.path.join(folder, 'backup.json')
            write_json(source, {'schema': cb.SCHEMA, 'vin': VIN, 'coding': None, 'ncd_captured': False})
            with self.assertRaisesRegex(bi.InstallerError, 'no usable'):
                bi.do_restore_coding(lambda _: None, source, confirm=True)
            run.assert_not_called()

    def test_pending_verification_is_nonzero(self):
        with patch.object(bi, 'do_full_setup', return_value=bi.NeedsAttention('Verification pending')), \
                patch('builtins.print'), self.assertRaises(SystemExit) as result:
            bi.main(['full-setup', '--vin', VIN, '--no-flash', '--no-store'])
        self.assertEqual(result.exception.code, 3)

    def test_dry_run_preserves_missing_cafd_status(self):
        with patch.object(bi, '_run_coding', return_value=(3, [])), \
                patch('builtins.print') as output, self.assertRaises(SystemExit) as result:
            bi.main(['restore-coding', '--dry-run', '--backup', __file__])
        self.assertEqual(result.exception.code, 3)
        self.assertIn('no assigned CAFD', str(output.call_args_list))


if __name__ == '__main__':
    unittest.main(verbosity=2)
