#!/usr/bin/env python3
"""The EXTERNAL coding-tool adapter (installer/coding_external.py) and its one-click cascade.

    python3 installer/tests/test_coding_external.py

Background: the "full handoff" - the operator's own coding tool does the whole backup / restore, and
one-click just auto-invokes it (subprocess or HTTP) and waits. The installer holds no credential. These
tests use the shipped stub (installer/external/mgu-code-tool) and tiny inline command signers; no car.

Proves (no car, no credential):
  - no tool configured: is_available()/available_ops() empty, restore() raises
  - a command tool: backup writes the .ncd the installer asked for; restore is invoked with it and a
    success_regex is enforced; a non-zero exit becomes CodingToolError
  - the shipped stub runs for backup and restore
  - the one-click RESTORE cascade picks external tool over signer over manual
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'installer'))

import coding_external as ce            # noqa: E402
import coding_backup as cb              # noqa: E402
import bimmhacks_installer as bi        # noqa: E402

STUB = os.path.join(REPO, 'installer', 'external', 'mgu-code-tool')
VIN = 'WBA12345678901234'


def quiet(_m):
    pass


class Configured(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='codingtool-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf = os.path.join(self.d, 'mgu-coding-tool.json')
        self._env = os.environ.get('BIMMHACKS_CODING_TOOL')
        os.environ['BIMMHACKS_CODING_TOOL'] = self.conf
        self.addCleanup(lambda: (os.environ.__setitem__('BIMMHACKS_CODING_TOOL', self._env)
                                 if self._env is not None else os.environ.pop('BIMMHACKS_CODING_TOOL', None)))

    def write(self, obj):
        with open(self.conf, 'w') as f:
            json.dump(obj, f)

    def stub_conf(self):
        self.write({'type': 'command',
                    'backup': {'command': [sys.executable, STUB, 'backup', '--vin', '{vin}',
                                           '--ip', '{ip}', '--out', '{ncd_out}']},
                    'restore': {'command': [sys.executable, STUB, 'restore', '--vin', '{vin}',
                                            '--ip', '{ip}', '--in', '{ncd_in}'], 'success_regex': 'RESTORE OK'}})


class Adapter(Configured):
    def test_no_tool_is_unavailable(self):
        self.assertEqual(ce.available_ops(), [])
        self.assertFalse(ce.is_available('backup'))
        self.assertFalse(ce.is_available('restore'))
        with self.assertRaises(ce.CodingToolError):
            ce.restore('/nope.ncd', vin=VIN, ip='169.254.26.51', log=quiet)

    def test_stub_backup_then_restore(self):
        self.stub_conf()
        self.assertEqual(sorted(ce.available_ops()), ['backup', 'restore'])
        ncd = os.path.join(self.d, 'out.ncd')
        got = ce.backup(vin=VIN, ip='169.254.26.51', ncd_out=ncd, log=quiet)
        self.assertEqual(got, ncd)
        self.assertTrue(os.path.isfile(ncd))                 # the tool wrote the .ncd we asked for
        ce.restore(ncd, vin=VIN, ip='169.254.26.51', log=quiet)   # success_regex "RESTORE OK" satisfied

    def test_success_regex_is_enforced(self):
        self.write({'type': 'command',
                    'restore': {'command': [sys.executable, '-c', 'print("nope")'], 'success_regex': 'RESTORE OK'}})
        with self.assertRaises(ce.CodingToolError):
            ce.restore(None, vin=VIN, ip='1.2.3.4', log=quiet)

    def test_nonzero_exit_is_a_failure(self):
        self.write({'type': 'command', 'restore': {'command': [sys.executable, '-c', 'import sys;sys.exit(3)']}})
        with self.assertRaises(ce.CodingToolError):
            ce.restore(None, vin=VIN, ip='1.2.3.4', log=quiet)

    def test_placeholders_are_substituted(self):
        # the tool receives the real vin/ip in its argv
        out = os.path.join(self.d, 'rec.txt')
        self.write({'type': 'command',
                    'restore': {'command': [sys.executable, '-c',
                                            'import sys;open(sys.argv[1],"w").write(" ".join(sys.argv[2:]));print("RESTORE OK")',
                                            out, '{vin}', '{ip}'], 'success_regex': 'RESTORE OK'}})
        ce.restore(None, vin=VIN, ip='169.254.26.51', log=quiet)
        with open(out) as stream:
            self.assertEqual(stream.read(), '%s 169.254.26.51' % VIN)


class OneClickCascade(unittest.TestCase):
    """RESTORE picks external tool -> signer -> manual, by what is configured."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='cascade-')
        self.addCleanup(shutil.rmtree, self.d, True)
        snap = {'schema': cb.SCHEMA, 'vin': VIN, 'taken': '20261202T120000Z',
                'ncd_captured': True, 'ncd_protocol': 'confirmed',
                'cafd': [{'version': '000000AB', 'trip': '001.002.003'}],
                'coding': {'cafd': '000000AB', 'version': '001.002.003', 'dids': {'0x3000': 'abcd'}}}
        self.txt = cb.write(snap, self.d, log=quiet)
        self.bj = self.txt[:-4] + '.json'
        # stub out the car-touching actions; record which restore path ran
        self.ran = []
        saved = {n: getattr(bi, n) for n in ('do_backup_coding', 'do_root', 'do_restore_coding',
                 'do_restore_coding_external', 'do_restart_head_unit', 'do_verify_coding', 'do_store_install', 'find_node',
                 'find_ssh', 'ip_from_key', 'newest_enrolled_key', 'latest_coding_backup',
                 'coding_tool_available', 'coding_signer_configured', 'CODING_BACKUP_DIR')}
        self.addCleanup(lambda: [setattr(bi, n, v) for n, v in saved.items()])
        bi.CODING_BACKUP_DIR = self.d
        key = os.path.join(self.d, 'id_rsa')
        with open(key, 'w') as f:
            f.write('k')
        bi.do_backup_coding = lambda log, **k: self.txt
        bi.latest_coding_backup = lambda out_dir=None, vin=None: self.bj
        bi.do_root = lambda *a, **k: key
        bi.do_restart_head_unit = lambda *a, **k: None
        bi.do_verify_coding = lambda *a, **k: True
        bi.do_store_install = lambda *a, **k: self.ran.append('store')
        bi.find_node = lambda: 'node'; bi.find_ssh = lambda: 'ssh'
        bi.ip_from_key = lambda k: '169.254.26.51'; bi.newest_enrolled_key = lambda vin=None, strict=False: key
        bi.do_restore_coding = lambda log, bj, **k: self.ran.append('signer') or 0
        bi.do_restore_coding_external = lambda log, bj, ncd, **k: self.ran.append('external')

    def run_oneclick(self):
        return bi.do_full_setup(lambda m: None, VIN, 'id8-bdc3', ['backup', 'flash', 'restore', 'store'])

    def test_external_tool_wins(self):
        bi.coding_tool_available = lambda op: True
        bi.coding_signer_configured = lambda: True
        result = self.run_oneclick()
        self.assertEqual(self.ran, ['external'])
        self.assertIn('the external tool reported success', str(result))

    def test_signer_when_no_external(self):
        bi.coding_tool_available = lambda op: False
        bi.coding_signer_configured = lambda: True
        self.run_oneclick()
        self.assertEqual(self.ran, ['signer', 'store'])

    def test_stops_before_flash_when_neither_is_configured(self):
        bi.coding_tool_available = lambda op: False
        bi.coding_signer_configured = lambda: False
        bi.do_root = lambda *args, **kwargs: self.fail('Unexpected flash')
        with self.assertRaisesRegex(bi.InstallerError, 'Automatic restore is unavailable'):
            self.run_oneclick()
        self.assertEqual(self.ran, [])

    def test_external_backup_cannot_be_restored_by_native_signer(self):
        backup = cb.load_backup(self.bj)
        backup.update(ncd_protocol='external', coding=None)
        with open(self.bj, 'w') as stream:
            json.dump(backup, stream)
        bi.coding_tool_available = lambda op: False
        bi.coding_signer_configured = lambda: True
        bi.do_root = lambda *args, **kwargs: self.fail('Unexpected flash')
        with self.assertRaisesRegex(bi.InstallerError, 'external backup requires'):
            self.run_oneclick()


if __name__ == '__main__':
    unittest.main(verbosity=2)
