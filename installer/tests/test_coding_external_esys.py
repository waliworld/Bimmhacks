#!/usr/bin/env python3
"""The E-Sys batch wrapper (installer/external/esys-batch) and its wiring into the external-coding
adapter.

    python3 installer/tests/test_coding_external_esys.py

Background: esys-batch is the `type: command` tool that delegates the security-gated coding
backup / restore to E-Sys' client-server batch mode. E-Sys carries its own authorization; Bimmhacks
holds no credential and never signs coding. These tests fake E-Sys with a tiny inline command
(set through BIMMHACKS_ESYS_*_CMD), so nothing here needs E-Sys or a car.

Proves:
  - unconfigured restore fails cleanly (never a false "RESTORE OK")
  - a configured backup writes the exact .ncd the wrapper was asked for; restore maps to success
  - the boundary guard refuses E-Sys' local NCD signing (USE_LOCAL_NCD), in the command or the env
  - a "success" that writes no .ncd is still a failure
  - through coding_external.py: backup/restore drive esys-batch, and the one-click cascade sees
    coding_mode() == 'external'
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'installer'))

import coding_external as ce            # noqa: E402
import bimmhacks_installer as bi        # noqa: E402

ESYS = os.path.join(REPO, 'installer', 'external', 'esys-batch')
PY = sys.executable
VIN = 'WBA12345678901234'
IP = '169.254.26.51'

# A fake "E-Sys" that writes a minimal valid .ncd (Motorola S-record) to its last argument.
WRITE_NCD = "import sys;open(sys.argv[1],'w').write('S00F0000636F64696E672D74657374B2\\nS9030000FC\\n')"
# A fake "E-Sys" that just reports success and writes nothing.
SAY_OK = "print('coded ok')"


def _fake_cmd(script, with_ncd=False):
    parts = '%s -c %s' % (shlex.quote(PY), shlex.quote(script))
    return parts + (' {ncd}' if with_ncd else '')


def run_wrapper(args, env_extra=None):
    """Run esys-batch as a subprocess with a clean, isolated environment."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith('BIMMHACKS_ESYS') and k != 'USE_LOCAL_NCD'}
    if env_extra:
        env.update(env_extra)
    return subprocess.run([PY, ESYS] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, env=env)


def quiet(_m):
    pass


class Wrapper(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='esys-')
        self.addCleanup(shutil.rmtree, self.d, True)

    def _ncd(self, name='in.ncd'):
        path = os.path.join(self.d, name)
        with open(path, 'w') as f:
            f.write('S9030000FC\n')
        return path

    def test_restore_unconfigured_fails_cleanly(self):
        r = run_wrapper(['restore', '--vin', VIN, '--ip', IP, '--in', self._ncd()])
        self.assertEqual(r.returncode, 3)
        self.assertIn('not configured', r.stdout)
        self.assertNotIn('RESTORE OK', r.stdout)

    def test_backup_writes_the_requested_ncd(self):
        out = os.path.join(self.d, 'cap.ncd')
        r = run_wrapper(['backup', '--vin', VIN, '--ip', IP, '--out', out],
                        {'BIMMHACKS_ESYS_BACKUP_CMD': _fake_cmd(WRITE_NCD, with_ncd=True)})
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('BACKUP OK', r.stdout)
        self.assertTrue(os.path.isfile(out))

    def test_restore_success_is_mapped(self):
        r = run_wrapper(['restore', '--vin', VIN, '--ip', IP, '--in', self._ncd()],
                        {'BIMMHACKS_ESYS_RESTORE_CMD': _fake_cmd(SAY_OK)})
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('RESTORE OK', r.stdout)

    def test_refuses_local_signing_in_command(self):
        r = run_wrapper(['restore', '--vin', VIN, '--ip', IP, '--in', self._ncd()],
                        {'BIMMHACKS_ESYS_RESTORE_CMD': _fake_cmd(SAY_OK) + ' USE_LOCAL_NCD=1'})
        self.assertEqual(r.returncode, 2)
        self.assertIn('refusing', r.stdout)
        self.assertNotIn('RESTORE OK', r.stdout)

    def test_refuses_local_signing_in_env(self):
        r = run_wrapper(['restore', '--vin', VIN, '--ip', IP, '--in', self._ncd()],
                        {'BIMMHACKS_ESYS_RESTORE_CMD': _fake_cmd(SAY_OK), 'USE_LOCAL_NCD': '1'})
        self.assertEqual(r.returncode, 2)
        self.assertIn('refusing', r.stdout)

    def test_backup_success_without_file_is_a_failure(self):
        out = os.path.join(self.d, 'missing.ncd')
        r = run_wrapper(['backup', '--vin', VIN, '--ip', IP, '--out', out],
                        {'BIMMHACKS_ESYS_BACKUP_CMD': _fake_cmd(SAY_OK)})
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.isfile(out))

    def test_restore_missing_ncd_fails(self):
        r = run_wrapper(['restore', '--vin', VIN, '--ip', IP, '--in', os.path.join(self.d, 'nope.ncd')],
                        {'BIMMHACKS_ESYS_RESTORE_CMD': _fake_cmd(SAY_OK)})
        self.assertEqual(r.returncode, 2)
        self.assertNotIn('RESTORE OK', r.stdout)


class Adapter(unittest.TestCase):
    """coding_external.py drives esys-batch, and the cascade reports 'external'."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='esys-adapter-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf = os.path.join(self.d, 'mgu-coding-tool.json')
        with open(self.conf, 'w') as f:
            json.dump({'type': 'command',
                       'backup': {'command': [PY, ESYS, 'backup', '--vin', '{vin}',
                                              '--ip', '{ip}', '--out', '{ncd_out}']},
                       'restore': {'command': [PY, ESYS, 'restore', '--vin', '{vin}',
                                               '--ip', '{ip}', '--in', '{ncd_in}'],
                                   'success_regex': 'RESTORE OK'}}, f)
        self._set('BIMMHACKS_CODING_TOOL', self.conf)
        self._set('BIMMHACKS_ESYS_BACKUP_CMD', _fake_cmd(WRITE_NCD, with_ncd=True))
        self._set('BIMMHACKS_ESYS_RESTORE_CMD', _fake_cmd(SAY_OK))

    def _set(self, key, value):
        old = os.environ.get(key)
        os.environ[key] = value
        self.addCleanup(lambda: (os.environ.__setitem__(key, old) if old is not None
                                 else os.environ.pop(key, None)))

    def test_adapter_backup_then_restore(self):
        self.assertEqual(sorted(ce.available_ops()), ['backup', 'restore'])
        ncd = os.path.join(self.d, 'out.ncd')
        self.assertEqual(ce.backup(vin=VIN, ip=IP, ncd_out=ncd, log=quiet), ncd)
        self.assertTrue(os.path.isfile(ncd))
        ce.restore(ncd, vin=VIN, ip=IP, log=quiet)   # success_regex "RESTORE OK" satisfied

    def test_cascade_is_external(self):
        self.assertTrue(bi.coding_tool_available('restore'))
        self.assertEqual(bi.coding_mode(), 'external')


if __name__ == '__main__':
    unittest.main(verbosity=2)
